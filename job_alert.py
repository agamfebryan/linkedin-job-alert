"""
LinkedIn Job Alert — GitHub v2 (GRATIS, tanpa Apify, tanpa token wajib).

Repo dasar (lisensi MIT): speedyapply/JobSpy
  https://github.com/speedyapply/JobSpy
  Lisensi: MIT License, Copyright (c) 2023 Cullen Watson.
  JobSpy adalah library Python (`pip install python-jobspy`) yang mengambil
  lowongan dari LinkedIn, Indeed, ZipRecruiter, Glassdoor, SEEK, dan lain-lain.

Cara kerja scraper di repo ini (JUJUR — baca sebelum mengubah):
  1. JALUR UTAMA: endpoint publik LinkedIn Guest API (tanpa login, tanpa key):
       GET https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search
           ?keywords=...&location=...&f_TPR=r86400&f_E=2&start=0
       GET https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/<id>
     Jalur ini yang TERBUKTI jalan: 2026-12-03 15:44 WIB, HTTP 200, 10 job unik
     per halaman; dan 2026-12-04 ~02:02 WIB, 1 query "Junior Backend Developer"
     + filter Easy Apply mengembalikan 10 job unik (sempat 1x 429 lalu pulih
     setelah retry 20 detik).
  2. JALUR JOBSPY (OPSIONAL): bila environment variable USE_JOBSPY=1, script
     mencoba dulu `jobspy.scrape_jobs(site_name=["linkedin"], ...)` — library
     MIT di atas. Bila JobSpy mengembalikan job, hasilnya dipakai; bila kosong
     atau error (mis. 429), script OTOMATIS jatuh kembali ke jalur Guest API.
     JobSpy TIDAK dipaksakan sebagai jalur utama karena hasil test langsung
     2026-12-04 02:15 WIB dari mesin ini: JobSpy LinkedIn mengembalikan 0 job
     dengan error `response status code 429 (blocked: use a proxy)` — tanpa
     proxy, IP mesin ini dibatasi LinkedIn. Di GitHub Actions (IP berbeda)
     JobSpy mungkin jalan; di mesin ini tidak. Jangan mengklaim JobSpy jalan
     di semua tempat tanpa mengetesnya di tempat itu.

  Screening HR (skor 0-100), dedupe via seen_jobs.json, dan database CSV
  21 kolom dipertahankan dari versi Muse-run (folder linkedin-job-alert/).

Biaya: Rp0. GitHub Actions gratis 2.000 menit/bulan, Telegram gratis.
Risiko jujur: ini tetap akses otomatis ke halaman publik LinkedIn,
User Agreement LinkedIn melarang scraper/bot. IP GitHub Actions bisa kena
rate-limit 429 sewaktu-waktu — script sudah ada retry + jeda. Kalau 429
terus, turunkan frekuensi (mis. 2x sehari) dan kurangi query, atau pakai
proxy (JobSpy mendukung parameter `proxies`).
"""
import json, os, re, sys, time, html as html_mod
from pathlib import Path
import requests
from bs4 import BeautifulSoup

CONFIG_PATH = Path("config.json")
SEEN_PATH = Path("seen_jobs.json")
REPORT_PATH = Path("jobs_report.md")
NEW_PATH = Path("jobs_new.json")
DB_PATH = Path("jobs_database.csv")
DB_HEADER = ["job_id","tanggal_ditemukan","judul","perusahaan","lokasi","tipe","level","skor","skill_cocok","skill_belum_terlihat","kebutuhan","link","status","tanggal_lamar","catatan",
             "deskripsi_lengkap","tanggal_posting","mode_kerja","durasi","gaji_tertera","jumlah_pelamar"]
# Catatan kejujuran (upgrade 2026-12-04): sebelum upgrade, tipe selalu ditulis
# "Full-time" dan level "Entry level" (hardcode), tanggal posting kosong.
# Mulai upgrade ini: tipe/level diambil dari halaman detail bila ada, kalau
# tidak ada ditulis "Tidak tercantum" — jangan pernah menebak. Level tetap
# boleh "Entry level (filter pencarian f_E=2)" karena pencarian memang
# difilter entry level, dan itu dicatat apa adanya di kolom level.

SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
DETAIL_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{}"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9,id;q=0.8",
}

def load_config():
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

def load_seen():
    if SEEN_PATH.exists():
        try:
            return set(json.loads(SEEN_PATH.read_text(encoding="utf-8")))
        except Exception:
            return set()
    return set()

def get_with_retry(url, params=None, tries=3):
    for i in range(tries):
        r = requests.get(url, params=params, headers=HEADERS, timeout=30)
        if r.status_code == 200:
            return r.text
        if r.status_code == 429:
            wait = 20 * (i + 1)
            print(f"Rate-limit 429, tunggu {wait} detik...")
            time.sleep(wait)
            continue
        print(f"HTTP {r.status_code} untuk {url}, coba {i+1}/{tries}")
        time.sleep(3)
    return ""

def search_jobs_jobspy(cfg):
    """Jalur JobSpy (MIT) — opsional, hanya bila USE_JOBSPY=1.

    Mengembalikan list job dengan format yang sama seperti jalur Guest API,
    atau [] bila JobSpy gagal / kosong / tidak terinstall. Pemanggil WAJIB
    jatuh kembali ke Guest API bila hasilnya kosong — jangan pernah
    mengembalikan 0 job sebagai "tidak ada lowongan" hanya karena JobSpy
    diblokir 429.
    """
    try:
        from jobspy import scrape_jobs
    except Exception as e:
        print(f"JobSpy tidak tersedia ({e}) — pakai Guest API.")
        return []
    jobs = []
    for q in cfg["searchQueries"]:
        print(f"Cari via JobSpy: {q} ...")
        try:
            df = scrape_jobs(
                site_name=["linkedin"],
                search_term=q,
                location=cfg.get("location", "Indonesia"),
                results_wanted=cfg.get("maxJobsPerSearch", 10),
                hours_old=24,
                easy_apply=cfg.get("easyApplyOnly", False) or None,
                verbose=1,
            )
        except Exception as e:
            print(f"JobSpy error untuk '{q}': {e}")
            continue
        errors = {}
        try:
            errors = df.attrs.get("errors", {}) or {}
        except Exception:
            pass
        if errors:
            print(f"JobSpy errors untuk '{q}': {errors}")
        if df is None or len(df) == 0:
            continue
        for _, row in df.iterrows():
            url = str(row.get("job_url", "") or "")
            m = re.search(r"/jobs/view/(\d+)", url)
            jid = m.group(1) if m else str(row.get("id", "") or "")
            if not jid:
                continue
            jobs.append({
                "id": jid,
                "title": str(row.get("title", "") or ""),
                "company": str(row.get("company", "") or ""),
                "location": str(row.get("location", "") or ""),
                "postedAt": str(row.get("date_posted", "") or ""),
                "url": url or f"https://www.linkedin.com/jobs/view/{jid}",
                "description": str(row.get("description", "") or ""),
                "seniorityLevel": str(row.get("job_level", "") or ""),
                "employmentType": str(row.get("job_type", "") or ""),
                "applicants": "",
            })
        time.sleep(2)  # jeda antar query, hindari 429
    seen_ids, out = set(), []
    for j in jobs:
        if j["id"] not in seen_ids:
            seen_ids.add(j["id"])
            out.append(j)
    print(f"Total unik dari JobSpy: {len(out)} job")
    return out

def search_jobs_guest(cfg):
    """Jalur Guest API LinkedIn — jalur utama yang terbukti jalan."""
    jobs = []
    for q in cfg["searchQueries"]:
        params = {
            "keywords": q,
            "location": cfg.get("location", "Indonesia"),
            "f_TPR": "r86400",  # 24 jam terakhir
            "f_E": "2",         # 2 = Entry level (Junior)
            "start": 0,
        }
        # Filter "Melamar Mudah" (Easy Apply) — hanya bila easyApplyOnly=true
        # di config.json. Default false: semua lowongan masuk, termasuk yang
        # lamarnya lewat website perusahaan lain.
        if cfg.get("easyApplyOnly"):
            params["f_AL"] = "true"
        print(f"Cari: {q} ...")
        text = get_with_retry(SEARCH_URL, params=params)
        if not text:
            continue
        soup = BeautifulSoup(text, "html.parser")
        for card in soup.select("div.base-search-card"):
            urn = card.get("data-entity-urn", "")
            m = re.search(r"jobPosting:(\d+)", urn)
            if not m:
                continue
            jid = m.group(1)
            title_el = card.select_one("h3.base-search-card__title")
            comp_el = card.select_one("h4.base-search-card__subtitle a")
            loc_el = card.select_one("span.job-search-card__location")
            time_el = card.select_one("time.job-search-card__listdate")
            # Tanggal posting: atribut datetime lebih bisa diandalkan dari teks.
            posted = ""
            if time_el is not None:
                posted = time_el.get("datetime", "") or time_el.get_text(strip=True)
            jobs.append({
                "id": jid,
                "title": title_el.get_text(strip=True) if title_el else "",
                "company": comp_el.get_text(strip=True) if comp_el else "",
                "location": loc_el.get_text(strip=True) if loc_el else "",
                "postedAt": posted,
                "url": f"https://www.linkedin.com/jobs/view/{jid}",
                "description": "",
                "seniorityLevel": "",
                "employmentType": "",
                "applicants": "",
            })
        time.sleep(2)  # jeda antar query, hindari 429
    # Dedupe antar query
    seen_ids, out = set(), []
    for j in jobs:
        if j["id"] not in seen_ids:
            seen_ids.add(j["id"])
            out.append(j)
    print(f"Total unik dari pencarian: {len(out)} job")
    return out

def search_jobs(cfg):
    """Pilih jalur: JobSpy dulu bila USE_JOBSPY=1, kalau kosong/error jatuh
    ke Guest API. Default (tanpa env): Guest API langsung."""
    if os.environ.get("USE_JOBSPY") == "1":
        print("USE_JOBSPY=1 — mencoba JobSpy dulu...")
        jobs = search_jobs_jobspy(cfg)
        if jobs:
            return jobs
        print("JobSpy kosong/gagal — fallback ke Guest API.")
    return search_jobs_guest(cfg)

def fetch_detail(jid):
    """Kembalikan (deskripsi_lengkap, html_mentah). Deskripsi lengkap disimpan
    utuh ke jobs_new.json + kolom deskripsi_lengkap di CSV — ini bahan baku
    skor kesesuaian CV di website nanti."""
    text = get_with_retry(DETAIL_URL.format(jid), tries=3)
    if not text:
        return "", ""
    m = re.search(r'show-more-less-html__markup.*?>(.*?)</div>', text, re.S)
    if not m:
        return "", text
    raw = re.sub(r"<[^>]+>", " ", m.group(1))
    desc = html_mod.unescape(re.sub(r"\s+", " ", raw)).strip()
    return desc, text

def fetch_description(jid):
    desc, _ = fetch_detail(jid)
    return desc

def parse_detail_fields(description, html):
    """Parse info tambahan dari halaman detail + deskripsi. Semua field
    boleh kosong — kosong berarti 'tidak tercantum di LinkedIn', bukan 0.
    Jangan menebak gaji/durasi/jumlah pelamar."""
    text = f"{description} {re.sub('<[^>]+>', ' ', html or '')}"
    plain = html_mod.unescape(re.sub(r"\s+", " ", text)).strip()
    low = plain.lower()

    def _first(patterns):
        for pat in patterns:
            m = re.search(pat, plain, re.I)
            if m:
                return m.group(1).strip() if m.lastindex else m.group(0).strip()
        return ""

    # Tipe & level dari daftar kriteria LinkedIn ("Employment type", "Seniority level").
    # LinkedIn memakai kosakata terkontrol, jadi tangkap frasa persisnya saja.
    emp = _first([r"Employment type\s*[:\-]?\s*(Full-time|Part-time|Contract|Temporary|Internship)",
                  r"\b(Full-time|Part-time|Contract|Temporary|Internship)\b"])
    senior = _first([r"Seniority level\s*[:\-]?\s*(Entry level|Mid-Senior level|Associate|Director|Executive|Internship|Not Applicable)"])
    # Mode kerja dari teks deskripsi
    mode = ""
    if re.search(r"\bhybrid\b", low):
        mode = "Hybrid"
    elif re.search(r"\bremote\b", low):
        mode = "Remote"
    elif re.search(r"\bon[\s\-]?site\b", low):
        mode = "On-site"
    elif re.search(r"\bwfo\b", low):
        mode = "On-site"
    elif re.search(r"\bwfh\b", low):
        mode = "Remote"
    # Durasi: "6 months", "6 bulan", "1 year", dst. — cari di dekat kata duration/internship
    dur = _first([r"Duration\s*[:\-]?\s*(\d+\s*(?:months?|month|bulan|years?|year|tahun))",
                  r"(\d+\s*(?:months?|bulan))\s*(?:internship|magang|program|duration)?",
                  r"(\d+\s*(?:years?|tahun))\s*(?:contract|kontrak)?"])
    # Gaji: hanya bila tercantum eksplisit (Rp / IDR / $ / salary range)
    gaji = _first([r"(Rp[\d\.,\s]*(?:juta|jt|ribu|rb)?(?:\s*[-–]\s*Rp[\d\.,\s]*(?:juta|jt|ribu|rb)?)?)",
                   r"(IDR[\d\.,\s]*(?:juta|jt|ribu|rb)?(?:\s*[-–]\s*IDR[\d\.,\s]*(?:juta|jt|ribu|rb)?)?)",
                   r"(\$[\d,]+(?:\s*[-–]\s*\$[\d,]+)?\s*(?:per (?:year|month|hour))?)"])
    # Jumlah pelamar: "Be among the first 25 applicants", "X applicants", "X orang telah melamar"
    appl = _first([r"first\s+(\d+)\s+applicants",
                   r"(\d+)\s+applicants",
                   r"(\d+)\s+orang telah melamar",
                   r"over\s+(\d+)\s+applicants"])
    return {"employmentType": emp, "seniorityLevel": senior,
            "mode_kerja": mode, "durasi": dur,
            "gaji_tertera": gaji, "jumlah_pelamar": appl}

def extract_requirements(description, max_items=8):
    """Ambil kalimat kebutuhan dari deskripsi.
    PERBAIKAN 2026-12-04: fetch_detail meratakan deskripsi jadi SATU baris
    panjang (semua whitespace jadi spasi), jadi pecah per baris (\n) tidak
    pernah dapat apa-apa — satu baris >180 karakter selalu ditolak, lalu
    fallback hanya mencari Python/Java/SQL/dll sehingga lowongan testing
    (mis. UAT Tester AMK) dilaporkan "tidak ada kebutuhan" padahal deskripsi
    lengkapnya ada. Sekarang pecah per KALIMAT / per bullet."""
    if not description:
        return []
    reqs = []
    keywords = ["experience", "pengalaman", "familiar", "proficient", "knowledge",
                "skill", "ability", "must have", "required", "requirement",
                "bachelor", "degree", "understanding", "qualification",
                "candidate", "minimum", "preferred", "hands-on", "testing",
                "test case", "test execution"]
    parts = re.split(r"(?<=[.!])\s+|[\u2022\u25aa]\s*", description)
    for part in parts:
        line = part.strip(" \u2022\u25aa-*\t")
        if 15 <= len(line) <= 200 and any(k in line.lower() for k in keywords) and line not in reqs:
            reqs.append(line)
        if len(reqs) >= max_items:
            break
    if not reqs:
        for sent in re.split(r"(?<=[.!])\s+", description):
            if any(t in sent for t in ["Python", "Java", "JavaScript", "SQL", "React", "Go", "AWS", "Docker", "JIRA", "Kafka", "PostgreSQL", "TypeScript", ".NET", "C#"]):
                reqs.append(sent.strip()[:180])
            if len(reqs) >= 3:
                break
    return reqs

def score_job(job, cfg):
    text = f"{job.get('title','')} {job.get('description','')}".lower()
    title = job.get("title", "").lower()
    score, reasons, matched, missing = 50, [], [], []
    for skill in cfg.get("mustHaveSkills", []):
        if skill.lower() in text:
            score += 5; matched.append(skill)
        else:
            missing.append(skill)
    for skill in cfg.get("niceToHaveSkills", []):
        if skill.lower() in text:
            score += 3; matched.append(skill)
    for kw in cfg.get("hardExcludeKeywords", []):
        if kw.lower() in title:
            return 0, [f"Ditolak: judul mengandung '{kw}'"], matched, missing
    loc = (job.get("location") or "").lower()
    if any(p.lower() in loc for p in cfg.get("locationPreference", [])):
        score += 5; reasons.append(f"Lokasi cocok: {job.get('location')}")
    if "entry" in str(job.get("seniorityLevel") or "").lower():
        score += 8; reasons.append("Level entry — cocok untuk fresh graduate / junior")
    score = max(0, min(100, score))
    if matched:
        reasons.append(f"Skill cocok: {', '.join(matched[:6])}")
    if missing:
        reasons.append(f"Belum terlihat: {', '.join(missing[:4])}")
    return score, reasons, matched, missing

def send_telegram(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("Telegram tidak dikonfigurasi — skip kirim Telegram (isi TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID di Secrets)")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    for chunk in [text[i:i+3800] for i in range(0, len(text), 3800)] or [""]:
        if not chunk.strip():
            continue
        resp = requests.post(url, json={"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True}, timeout=30)
        print(f"Telegram status: {resp.status_code}")

def main():
    cfg = load_config()
    seen = load_seen()
    jobs = search_jobs(cfg)
    new_jobs, scored = [], []
    for job in jobs:
        jid = str(job.get("id"))
        if not jid or jid in seen:
            continue
        seen.add(jid)
        # Job dari JobSpy kadang sudah membawa deskripsi; kalau ada, pakai itu
        # dan jangan ambil detail lagi (hemat request = hemat 429).
        desc = job.get("description") or ""
        detail_html = ""
        if not desc:
            desc, detail_html = fetch_detail(jid)
            time.sleep(3)  # jeda antar detail, hindari 429 (terbukti kena 429 kalau 1 detik)
        job["description"] = desc
        fields = parse_detail_fields(desc, detail_html)
        job["employmentType"] = job.get("employmentType") or fields["employmentType"] or "Tidak tercantum"
        # Level: dari halaman detail / JobSpy bila ada; kalau tidak ada, jujur
        # katakan sumbernya filter pencarian entry level (f_E=2), bukan klaim LinkedIn.
        job["seniorityLevel"] = job.get("seniorityLevel") or fields["seniorityLevel"] or "Entry level (filter pencarian)"
        job["mode_kerja"] = fields["mode_kerja"]
        job["durasi"] = fields["durasi"]
        job["gaji_tertera"] = fields["gaji_tertera"]
        job["applicants"] = fields["jumlah_pelamar"]
        score, reasons, matched, missing = score_job(job, cfg)
        job["_score"] = score
        job["_reasons"] = reasons
        job["_requirements"] = extract_requirements(job.get("description", ""))
        new_jobs.append(job)
        if score >= cfg.get("minScore", 60):
            scored.append(job)
    SEEN_PATH.write_text(json.dumps(sorted(seen), indent=2), encoding="utf-8")
    NEW_PATH.write_text(json.dumps(scored, indent=2, ensure_ascii=False), encoding="utf-8")
    # Database spreadsheet (CSV): append-only, dedupe by job_id.
    # Kolom status/tanggal_lamar/catatan TIDAK pernah ditimpa — itu milik user.
    import csv as _csv, datetime as _dt
    _existing = set()
    if DB_PATH.exists():
        # Migrasi skema: bila header file lama belum sama dengan DB_HEADER
        # (mis. versi 15 kolom sebelum upgrade 2026-12-04), tulis ulang file
        # dengan header baru — nilai lama dipetakan per nama kolom, kolom
        # baru dikosongkan, kolom manual user (status/tanggal_lamar/catatan)
        # dipertahankan apa adanya.
        with open(DB_PATH, newline="", encoding="utf-8") as _f:
            _reader = _csv.DictReader(_f)
            _old_rows = list(_reader)
            _old_header = _reader.fieldnames or []
        if _old_header != DB_HEADER:
            with open(DB_PATH, "w", newline="", encoding="utf-8") as _f:
                _mw = _csv.DictWriter(_f, fieldnames=DB_HEADER)
                _mw.writeheader()
                for _r in _old_rows:
                    _mw.writerow({h: (_r.get(h) or "") for h in DB_HEADER})
            print(f"Migrasi skema CSV: {len(_old_header)} -> {len(DB_HEADER)} kolom, {len(_old_rows)} baris dipertahankan")
        for _row in _old_rows:
            _existing.add(str(_row.get("job_id", "")))
    else:
        with open(DB_PATH, "w", newline="", encoding="utf-8") as _f:
            _csv.writer(_f).writerow(DB_HEADER)
    _today = _dt.date.today().isoformat()
    with open(DB_PATH, "a", newline="", encoding="utf-8") as _f:
        _w = _csv.writer(_f)
        for _job in scored:
            _jid = str(_job.get("id"))
            if _jid in _existing:
                continue
            _existing.add(_jid)
            _matched = [s for s in cfg.get("mustHaveSkills", []) + cfg.get("niceToHaveSkills", []) if s.lower() in f"{_job.get('title','')} {_job.get('description','')}".lower()]
            _w.writerow([_jid, _today, _job.get("title"), _job.get("company"), _job.get("location"),
                         _job.get("employmentType"), _job.get("seniorityLevel"), _job.get("_score"),
                         ", ".join(_matched), "", " | ".join(_job.get("_requirements", [])[:5]),
                         _job.get("url"), "Belum dilamar", "", "",
                         _job.get("description", ""), _job.get("postedAt", ""),
                         _job.get("mode_kerja", ""), _job.get("durasi", ""),
                         _job.get("gaji_tertera", ""), _job.get("applicants", "")])
    if not new_jobs:
        REPORT_PATH.write_text("# LinkedIn Job Alert — tidak ada job baru hari ini\n\nTidak ada lowongan baru untuk pencarian di config.json.\n", encoding="utf-8")
        print("Tidak ada job baru.")
        return
    scored_sorted = sorted(scored, key=lambda x: x["_score"], reverse=True)
    lines = ["# LinkedIn Job Alert — Job Baru (GRATIS, tanpa Apify)\n"]
    lines.append(f"Total baru ditemukan: **{len(new_jobs)}**, lolos screening (skor ≥ {cfg.get('minScore', 60)}): **{len(scored_sorted)}**\n")
    for job in scored_sorted:
        lines.append(f"## {job.get('title')} — {job.get('company')}")
        lines.append(f"- **Lokasi:** {job.get('location')} | **Tipe:** {job.get('employmentType')} | **Level:** {job.get('seniorityLevel')}")
        _extra = " | ".join(f"{k}: {v}" for k, v in [
            ("Mode", job.get("mode_kerja")), ("Durasi", job.get("durasi")),
            ("Gaji", job.get("gaji_tertera")), ("Pelamar", job.get("applicants"))] if v)
        if _extra:
            lines.append(f"- **Info lain:** {_extra}")
        lines.append(f"- **Diposting:** {job.get('postedAt') or 'tidak tercantum'}")
        lines.append(f"- **Skor HR:** {job['_score']}/100 — {'; '.join(job['_reasons'])}")
        if job["_requirements"]:
            lines.append("- **Kebutuhan:**")
            for req in job["_requirements"]:
                lines.append(f"  - {req}")
        lines.append(f"- **Link:** {job.get('url')}\n")
    if len(scored_sorted) < len(new_jobs):
        lines.append(f"\n> {len(new_jobs)-len(scored_sorted)} job baru lainnya di bawah skor {cfg.get('minScore', 60)} — lihat jobs_new.json / log Actions.\n")
    report = "\n".join(lines)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(report)
    for job in scored_sorted:
        msg = (
            f"💼 {job.get('title')} — {job.get('company')}\n"
            f"📍 {job.get('location')} | {job.get('employmentType')} | {job.get('postedAt')}\n"
            f"⭐ Skor HR: {job['_score']}/100\n"
            f"✅ {'; '.join(job['_reasons'][:2])}\n"
        )
        if job["_requirements"]:
            msg += "Kebutuhan:\n" + "\n".join(f"• {r}" for r in job["_requirements"][:5]) + "\n"
        msg += f"🔗 {job.get('url')}"
        send_telegram(msg)

if __name__ == "__main__":
    main()
