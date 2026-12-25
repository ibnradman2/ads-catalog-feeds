# -*- coding: utf-8 -*-
"""ناشر ملفات المنتجات: التوليد، وشرط القبول، والنسخ إلى المستودع، والرفع، والتحقق من الروابط."""
import datetime as dt
import json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

import requests

from pf_common import (BASE_URL, BUILD, DASH, FEEDS, IN_CI, LANG_FILE, MIN_LANG_RATIO, MIN_RATIO,
                       POLL_SECONDS, REPO, UA, VOLATILE, count_products, die, sh)

DEVICE_TAG = "device-alive"
DEVICE_MINUTES = 90          # الجهاز ينشر كل ساعة: إن نجح خلال هذه المدة تخطى ناشر GitHub دوره


def build_feeds():
    """يشغّل مولّد الملفات الوسيطة داخل هذه العملية نفسها."""
    sys.path.insert(0, DASH)
    import catalog_feed_proxy as p
    argv = sys.argv
    sys.argv = [os.path.join(DASH, "catalog_feed_proxy.py")]      # حتى لا يرث --dry-run وغيره
    try:
        p.main()
    except Exception as e:
        die(f"فشل توليد الملفات الوسيطة — {type(e).__name__}: {str(e)[:200]}")
    finally:
        sys.argv = argv
    rep_path = os.path.join(BUILD, "catalog_feed_proxy.json")
    if not os.path.exists(rep_path):
        die("لم يُكتب build" + chr(92) + "catalog_feed_proxy.json — المولّد لم يكمل عمله.")
    return json.load(open(rep_path, encoding="utf-8"))


def gate(proxy_report):
    """يقارن الملفات الجديدة بالمنشور حاليًّا ويوقف النشر عند أي نقص.

    يعيد قائمة (اسم الملف، منتجات جديدة، روابط معدَّلة، منتجات منشورة سابقًا).
    """
    fresh = {f["file"]: f for f in proxy_report.get("files", []) if f.get("file")}
    if not fresh:
        die("المولّد لم ينتج أي ملف. تحقّق من اتصال الإنترنت ومن مصادر سلة.")

    published = sorted(n for n in os.listdir(REPO) if n.endswith(".xml"))
    rows, problems, hold = [], [], set()
    for name in published:
        if name.endswith("-reviews.xml"):
            continue   # ملف التقييمات (P-merchant-022) يولّده feed_reviews لا المولّد الوسيط
        old_n = count_products(os.path.join(REPO, name))
        f = fresh.get(name)
        if not f:
            msg = f"{name}: كان منشورًا ولم يُولَّد الآن (تعذّر تحميل ملف سلة المصدر)."
            if LANG_FILE.search(name):
                print("تحذير: " + msg + " تبقى النسخة المنشورة.")
            else:
                problems.append(msg)
            continue
        new_n = f.get("products") or 0
        if old_n and new_n < old_n * MIN_RATIO:
            msg = f"{name}: المنتجات {new_n} مقابل {old_n} منشورة — أقلّ من {int(MIN_RATIO*100)}%."
            if LANG_FILE.search(name):
                # الملف الإنجليزي يستبعد كل ترجمة قديمة عمدًا، فنقصه تحذير لا يوقف نشر الملفات العربية.
                print("تحذير: " + msg)
                if new_n < old_n * MIN_LANG_RATIO:
                    # انهيار لا استبعاد: ملف لغة بمنتج أو منتجين ينزل بعدد السلع النشطة في Merchant (2026-10-12)
                    print("   ← يُحجب هذا الملف وتبقى النسخة المنشورة.")
                    hold.add(name)
            else:
                problems.append(msg)
    if hold:
        alert_hold(hold)
    if problems:
        die("شرط القبول لم يتحقّق:\n  - " + "\n  - ".join(problems))

    for name, f in sorted(fresh.items()):
        if name in hold:
            continue
        src = os.path.join(FEEDS, name)
        if not os.path.exists(src):
            die(f"{name}: المولّد أعلن إنتاجه ولم يوجد في build" + chr(92) + "feeds.")
        rows.append({"file": name, "products": f.get("products"), "links": f.get("links"),
                     "bytes": os.path.getsize(src),
                     "previous_products": count_products(os.path.join(REPO, name))})
    return rows


def alert_hold(names):
    """ملف لغة حُجب لانهياره: يُسجَّل مشكلةً في ميزان الشغل (المادة 229) ليصلح سببه، ولا يمرّ صامتًا."""
    text = ("حُجب نشر ملفات لغة انهار عدد منتجاتها (بقيت النسخة المنشورة): " + "، ".join(sorted(names))
            + ". السبب في سجل النشر: ابحث عن «يُحجب» ثم أصلح المولّد (المادة 255).")
    board = os.path.join(os.path.dirname(REPO), "routines", "board.py")   # محليًّا C:ds-api؛ وعلى GitHub لا يوجد
    if os.path.exists(board):
        try:
            subprocess.run([sys.executable, board, "add", "--kind", "problem", "--text", text, "--scope", "feeds",
                            "--by", "publish_feeds"], timeout=60, capture_output=True)
        except Exception as e:  # noqa: BLE001
            print("تعذّر تسجيل التنبيه في ميزان الشغل: " + str(e)[:80])
    print("تنبيه: " + text)


def copy_in(rows):
    """ينسخ الملفات إلى المستودع ويعيد أسماء ما تغيّر فعلًا.

    تاريخ البناء (lastBuildDate) يتغيّر في كل تحميل من سلة ولو لم يتغيّر منتج واحد،
    فيُستثنى من المقارنة حتى لا ينتفخ المستودع بنسخة يوميّة لا جديد فيها.
    """
    for r in rows:
        data = open(os.path.join(FEEDS, r["file"]), "rb").read()
        dst = os.path.join(REPO, r["file"])
        if os.path.exists(dst) and VOLATILE.sub(b"", open(dst, "rb").read()) == VOLATILE.sub(b"", data):
            r["changed"] = False
            continue
        open(dst, "wb").write(data)
        r["changed"] = True
    sh(["git", "add", "-A"])
    out = sh(["git", "status", "--porcelain"])
    return [l[3:].strip().strip('"') for l in out.splitlines() if l.strip()]


def ensure_git_identity():
    sh(["git", "config", "user.name", "ibnradman2"])
    sh(["git", "config", "user.email", "ibnradman2@users.noreply.github.com"])
    sh(["git", "config", "core.autocrlf", "false"])
    if IN_CI:
        return   # على Actions يتولّى actions/checkout صلاحية الرفع بـGITHUB_TOKEN
    # مساعد اعتماد غير تفاعلي، حتى لا تتوقّف المهمة المجدولة على نافذة تسجيل دخول
    sh(["git", "config", "--replace-all", "credential.helper", ""])
    sh(["git", "config", "--add", "credential.helper", "!gh auth git-credential"])


def whole_files(mine):
    """بعد الدمج: كل ملف منتجات أو نصوص (في جذر المستودع) يعود كاملًا كما هو في بنائنا الأحدث، لا خليطًا من بناءين.
    وما أضافه البعيد وحده يبقى، والكود (في ci) يبقى مدموجًا."""
    names = [n for n in sh(["git", "diff", "--name-only", "--diff-filter=d", "HEAD", mine]).splitlines()
             if "/" not in n and n.endswith((".xml", ".json"))]
    for i in range(0, len(names), 50):
        sh(["git", "checkout", mine, "--", *names[i:i + 50]])
    if names:
        sh(["git", "commit", "-q", "-m", "ملفات المنتجات كاملة كما بُنيت، بعد رفعين متزامنين"])


def sync_first():
    """قبل البناء: نسخة الجهاز تصير فوق آخر رفع بعيد، ولا يُكتم الفشل.

    كان الجلب يُرفض بصمت إن كتب محرك الترجمة في ملفات النصوص بعد آخر رفع وغيّرها ناشر GitHub أيضًا، فيُبنى الرفع
    على نسخة قديمة ثم يُرفض (2026-12-22 05:00، وقبله 22 مرة منذ 2026-09-27). فالتعديل المحلي يُحفظ أولًا."""
    behind = lambda: sh(["git", "rev-list", "--count", "HEAD..origin/main"], check=False) not in ("", "0")
    sh(["git", "fetch", "-q", "origin", "main"], check=False)
    if not behind():
        return
    if sh(["git", "status", "--porcelain"], check=False):
        sh(["git", "add", "-A"])
        sh(["git", "commit", "-q", "-m", "تعديلات محلية قبل الجلب"])
    if sh(["git", "rev-list", "--count", "origin/main..HEAD"], check=False) in ("", "0"):
        sh(["git", "merge", "-q", "--ff-only", "origin/main"], check=False)
    else:
        # تفرّع الفرعان: يُدمج البعيد وتبقى ملفاتنا كاملة، فالبناء بعد لحظات يكتبها من سلة. بغير هذا توقّف النشر المحلي 101 ساعة
        # (2026-10-15). «-X ours» لا «-s ours»: الثاني يرمي كل ما أضافه البعيد، فحذف دمجُ 2026-12-04 سير العمل pages.yml
        # فتعطل فحص الصفحات من GitHub وفشلت مهمة google_revive (P-google_revive-pages).
        mine = sh(["git", "rev-parse", "HEAD"])
        sh(["git", "merge", "-q", "-X", "ours", "--no-edit", "origin/main"], check=False)
        if sh(["git", "rev-parse", "-q", "--verify", "MERGE_HEAD"], check=False):
            # تعارض لا يحلّه «-X ours» (حذف مقابل تعديل): الطريقة القديمة، ثم إرجاع سير العمل من البعيد
            sh(["git", "merge", "--abort"], check=False)
            sh(["git", "merge", "-q", "-s", "ours", "--no-edit", "origin/main"], check=False)
            sh(["git", "checkout", "origin/main", "--", ".github"], check=False)
            if sh(["git", "status", "--porcelain", "--", ".github"], check=False):
                sh(["git", "commit", "-q", "-m", "إرجاع سير العمل من البعيد بعد الدمج", "--", ".github"], check=False)
        whole_files(mine)
    if behind():
        print("🔴 تعذّر الجلب: نسخة الجهاز أقدم من المنشور. الرفع سيربط فوقه ويأخذ ملفات هذا البناء كاملة.")


def beat():
    """بعد نشر ناجح من الجهاز: وسم واحد في المستودع بوقته. يقرؤه ناشر GitHub فلا ينشر الاثنان معًا."""
    sh(["git", "tag", "-f", "-a", DEVICE_TAG, "-m", "آخر نشر ناجح من الجهاز"], check=False)
    sh(["git", "push", "-q", "-f", "origin", "refs/tags/" + DEVICE_TAG], check=False)


def device_minutes(now=None):
    """على GitHub: كم دقيقة مضت على آخر نشر ناجح من الجهاز، أو None إن لم يُعرف (فينشر GitHub)."""
    ref = "refs/tags/" + DEVICE_TAG
    sh(["git", "fetch", "-q", "--depth", "1", "origin", f"+{ref}:{ref}"], check=False)
    t = sh(["git", "for-each-ref", "--format=%(taggerdate:unix)", ref], check=False)
    return int(((now or time.time()) - int(t)) // 60) if t.isdigit() else None


def push_main():
    """يرفع main. إن رُفض لتقدّم الأصل (تشغيلان متداخلان) يعيد ربط commit المحلي فوقه، ثم يأخذ ملفات البيانات من بنائنا كاملة.

    الدمج سطرًا بسطر يخلط بناءين للملف نفسه: في 2026-12-22 05:04 سقط 45 منتجًا من ملف جوجل لعسل الجبال، وأخذت 5 منتجات
    سعر منتج آخر، ومثله في ملفات لغاته التسعة. وشرط القبول يفحص قبل الدمج، فلم يره."""
    for _ in range(3):
        p = subprocess.run(["git", "push", "origin", "main"], cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if p.returncode == 0:
            return
        mine = sh(["git", "rev-parse", "HEAD"])
        sh(["git", "fetch", "-q", "origin", "main"])
        r = subprocess.run(["git", "rebase", "-X", "theirs", "origin/main"], cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode:
            sh(["git", "rebase", "--abort"], check=False)      # لا يبقى المستودع عالقًا في منتصف الربط
            die("تعذّر ربط الرفع فوق النسخة البعيدة: " + (r.stderr or r.stdout or "").strip()[:300])
        whole_files(mine)
    die("رُفض الرفع 3 مرات: " + (p.stderr or p.stdout or "").strip()[:300])


def push_code_only():
    """حين يفشل البناء (حظر سلة لعنوان المكتب): يرفع مجلد ci وحده فوق آخر رفع بعيد، ليصل تعديل الكود إلى ناشر GitHub.

    ملفات المنتجات لا تُرفع هنا: نسختها على الجهاز أقدم من نسخة GitHub وقت الحظر. وقبله بقي تعديل 2026-12-25 19:10 على الجهاز
    طوال الحظر (الترحيل 1313). يعيد True إن رفع. ولا يوقف شيئًا إن تعذّر."""
    git = lambda *a, env=None: subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                                              errors="replace", env=env)
    if IN_CI or git("merge-base", "--is-ancestor", "origin/main", "HEAD").returncode:
        return False                       # نسخة الجهاز لا تحوي آخر البعيد: رفعها قد يمسح كودًا أحدث
    names = git("diff", "--name-only", "origin/main", "HEAD", "--", "ci").stdout.split()
    if not names:
        return False
    try:
        for n in git("ls-tree", "-r", "--name-only", "HEAD", "ci").stdout.split():
            text = git("show", "HEAD:" + n).stdout if n in names else ""
            if text and n.endswith(".py"):
                compile(text, n, "exec")
            elif text and n.endswith(".json"):
                json.loads(text)
    except (SyntaxError, ValueError) as e:
        print(f"🔴 لم يُرفع كود ci: ملف معطوب ({type(e).__name__}: {str(e)[:120]})")
        return False
    ensure_git_identity()
    index = os.path.join(git("rev-parse", "--absolute-git-dir").stdout.strip(), "index-code-only")
    env = dict(os.environ, GIT_INDEX_FILE=index)
    try:
        for step in (("read-tree", "origin/main"), ("rm", "-r", "-f", "-q", "--cached", "ci"), ("read-tree", "--prefix=ci/", "HEAD:ci")):
            p = git(*step, env=env)
            if p.returncode:
                raise RuntimeError(p.stderr.strip()[:200])
        tree = git("write-tree", env=env).stdout.strip()
        sha = git("commit-tree", tree, "-p", "origin/main", "-m", "كود الناشر وحده: البناء المحلي متوقف").stdout.strip()
        p = git("push", "-q", "origin", sha + ":refs/heads/main") if sha else None
        if p is None or p.returncode:
            raise RuntimeError((p.stderr if p else "لم يُنشأ commit").strip()[:200])
    except RuntimeError as e:
        print("🔴 تعذّر رفع كود ci وحده: " + str(e))
        return False
    finally:
        if os.path.exists(index):
            os.remove(index)
    git("fetch", "-q", "origin", "main")
    print(f"رُفع كود ci وحده ({len(names)} ملفات) إلى ناشر GitHub — commit {sha[:8]}")
    return True


def publish(changed):
    ensure_git_identity()
    if not changed:
        sha = sh(["git", "rev-parse", "HEAD"])
        if not IN_CI and sh(["git", "rev-list", "--count", "origin/main..HEAD"], check=False) not in ("", "0"):
            push_main()   # commits محلية سابقة لم تُرفع (بعد دمج التفرّع)
            print("لا تغيير جديد، ورُفعت commits سابقة لم تُرفع.")
            return sha, True
        print("لا تغيير في الملفات — لا حاجة إلى رفع جديد.")
        return sha, False
    msg = "تحديث ملفات المنتجات " + dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    sh(["git", "commit", "-q", "-m", msg])
    push_main()
    sha = sh(["git", "rev-parse", "HEAD"])
    print(f"رُفع {len(changed)} ملفًّا — commit {sha[:8]}")
    return sha, True


def fresh_copy():
    """على الجهاز: يكتب نسخة كلاودفلير من آخر رفع في الحال، فهي ما تقرؤه جوجل وميتا (dashboard/feeds_copy.py). True إن ساوته."""
    try:
        import feeds_copy
        return feeds_copy.run(apply=True) == 0
    except Exception as e:  # noqa: BLE001
        print(f"🔴 نسخة كلاودفلير لم تُحدَّث ({type(e).__name__}: {str(e)[:120]}). تبقى قديمة حتى النسخ الساعي عند الدقيقة 37.")
        return False


def verify(rows, pushed, base=BASE_URL):
    """يتحقّق أن كل رابط يقدّم الملف الذي بُني نفسه، وينتظر انتشار النسخة الجديدة قبل أن يُطلب من جوجل سحبها.

    كان يقارن عدد المنتجات وحده، فقال «مطابق» للنسخة القديمة قبل وصول الجديدة: سحبها جوجل بأسعارها القديمة،
    ولم يُرَ الملف التالف الذي وصل بعدها (2026-12-22 05:04)."""
    deadline = time.time() + (POLL_SECONDS if pushed else 60)

    def same(r):
        r["url"] = base + r["file"]
        try:
            resp = requests.get(r["url"], headers={"User-Agent": UA}, timeout=60)
        except Exception as e:  # noqa: BLE001
            r["http_status"], r["served_products"], r["note"] = 0, None, type(e).__name__
            return False
        r["http_status"], r["content_type"] = resp.status_code, resp.headers.get("Content-Type", "")
        r["served_products"] = count_products(resp.content) if resp.status_code == 200 else None
        with open(os.path.join(FEEDS, r["file"]), "rb") as f:
            ok = resp.status_code == 200 and VOLATILE.sub(b"", resp.content) == VOLATILE.sub(b"", f.read())
        r["note"] = "مطابق" if ok else "النسخة المنشورة لم تطابق بعدُ"
        return ok

    # الموقع يبدّل الملفات كلها معًا: يُنتظر أصغر ملف تغيّر، ثم يُقرأ الباقي مرة واحدة
    first = min((r for r in rows if r.get("changed")), key=lambda r: r["bytes"], default=None) if pushed else None
    while first and not same(first) and time.time() < deadline:
        time.sleep(15)
    pending = list(rows)
    with ThreadPoolExecutor(8) as ex:
        while pending:
            pending = [r for r, ok in zip(pending, list(ex.map(same, pending))) if not ok]
            if not pending or time.time() > deadline:
                break
            time.sleep(20)
    return rows
