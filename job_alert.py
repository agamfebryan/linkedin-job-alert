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
  dipertahankan dari versi Muse-run (folder linkedin-job-alert/).

  ADOPSI 2026-12-04 (dari evaluasi 12 repo open-source, lihat
  research_notes/linkedin-job-alert-adopt-evaluation-20261204-0822/report.md):
  1. Funnel murah-dulu (pola avi-kwok): prefilter judul/tanggal sebelum fetch detail.
  2. Kebutuhan terstruktur + sub-skor (pola afprayogi): extract_requirements
     lama TIDAK diubah; kategorisasi dibangun di atasnya.
  3. JobSpy multi-sumber: LinkedIn + Indeed (ID) + SEEK; Guest API tetap default.
  4. Anti-429: jeda acak 3-7 detik, stop-on-429, rotasi query (opsional).
  5. Sumber JobStreet/Glints: TERIMPLEMENTASI sebagai fetcher opsional
     (extraSources, default MATI). Endpoint diverifikasi 2026-12-04 dari
     tools/offline_scraper.mjs repo afprayogi (commit 5bb942f) — dibaca
     kodenya saja, BELUM dites live; JobStreet rawan Cloudflare, Glints
     halaman 1 saja. Keduanya best-effort + berhenti setelah 2 blokir.
  6. Pencocokan CV gratis (keyword/skill, tanpa torch/API berbayar), hanya
     top-10 job/run, hanya bila cv_profile.json terisi; bila kosong di-SKIP.
  7. Heartbeat Telegram HANYA saat run gagal + mode --seed.
  8. Dashboard HTML statis: generate_dashboard.py (dipanggil workflow).

Biaya: Rp0. GitHub Actions gratis 2.000 menit/bulan, Telegram gratis.
Risiko jujur: ini tetap akses otomatis ke halaman publik LinkedIn,
User Agreement LinkedIn melarang scraper/bot. IP GitHub Actions bisa kena
rate-limit 429 sewaktu-waktu — script sudah ada retry + jeda. Kalau 429
terus, turunkan frekuensi (mis. 2x sehari) dan kurangi query, atau pakai
proxy (JobSpy mendukung parameter `proxies`).
"""
import argparse, json, os, random, re, sys, time, html as html_mod
from datetime import date, datetime, timezone
from pathlib import Path
import requests
from bs4 import BeautifulSoup

CONFIG_PATH = Path("config.json")
SEEN_PATH = Path("seen_jobs.json")
REPORT_PATH = Path("jobs_report.md")
NEW_PATH = Path("jobs_new.json")
DB_PATH = Path("jobs_database.csv")
DB_HEADER = ["job_id","tanggal_ditemukan","judul","perusahaan","lokasi","tipe","level","skor","skill_cocok","skill_belum_terlihat","kebutuhan","link","status","tanggal_lamar","catatan",
             "deskripsi_lengkap","tanggal_posting","mode_kerja","durasi","gaji_tertera","jumlah_pelamar",
             "sumber","sub_skor","pengalaman_tahun","pendidikan","skor_cv"]
# Kolom 22-26 (adopsi 2026-12-04): sumber = linkedin/indeed/seek/dll;
# sub_skor = rincian skor ("dasar 50 | skill 18 | lokasi 5 | level 8");
# pengalaman_tahun = syarat pengalaman dari deskripsi ("0", "min 3", "");
# pendidikan = syarat pendidikan ("S1 Informatika", ""); skor_cv = skor
# kecocokan CV 0-100, kosong bila cv_profile.json belum diisi.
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

# Anti-429 (adopsi 2026-12-04, ide dari JobSpy/spinlud/Job-Alert-Bot):
# hitung event 429 dalam satu run; bila mencapai ambang, run berhenti sopan
# (stop-on-429) dan jadwal berikutnya yang melanjutkan — jangan paksa retry.
_RATE_LIMIT_EVENTS = 0
_STOP_AFTER_429 = 2  # diisi ulang dari config di main()

def sleep_random(lo, hi):
    """Jeda acak lo-hi detik — pola request yang kurang robotik."""
    time.sleep(random.uniform(lo, hi))

def get_with_retry(url, params=None, tries=3):
    global _RATE_LIMIT_EVENTS
    for i in range(tries):
        r = requests.get(url, params=params, headers=HEADERS, timeout=30)
        if r.status_code == 200:
            return r.text
        if r.status_code == 429:
            _RATE_LIMIT_EVENTS += 1
            wait = 20 * (i + 1)
            print(f"Rate-limit 429 (event ke-{_RATE_LIMIT_EVENTS} di run ini), tunggu {wait} detik...")
            time.sleep(wait)
            continue
        print(f"HTTP {r.status_code} untuk {url}, coba {i+1}/{tries}")
        time.sleep(3)
    return ""

def rate_limit_stop():
    """True bila run harus berhenti sopan karena terlalu banyak 429."""
    return _RATE_LIMIT_EVENTS >= _STOP_AFTER_429

def search_jobs_jobspy(cfg):
    """Jalur JobSpy (MIT) — opsional, hanya bila USE_JOBSPY=1.

    Adopsi 2026-12-04: JobSpy dipromosikan jadi jalur MULTI-SUMBER —
    LinkedIn + Indeed (Indonesia) + SEEK, bukan LinkedIn saja. hours_old=24
    (hanya 24 jam terakhir), dan errors per board dari df.attrs["errors"]
    dicatat di log (mis. {"linkedin": "response status code 429 ..."}).
    Gaji terstruktur JobSpy (min/max/currency/interval) dipetakan ke
    gaji_tertera; job_level/job_type dipakai apa adanya.

    Mengembalikan list job dengan format yang sama seperti jalur Guest API,
    atau [] bila JobSpy gagal / kosong / tidak terinstall. Pemanggil WAJIB
    jatuh kembali ke Guest API bila hasilnya kosong — jangan pernah
    mengembalikan 0 job sebagai "tidak ada lowongan" hanya karena JobSpy
    diblokir 429. Guest API TETAP default; JobSpy tidak pernah wajib.
    """
    try:
        from jobspy import scrape_jobs
    except Exception as e:
        print(f"JobSpy tidak tersedia ({e}) — pakai Guest API.")
        return []
    # Urutan sumber: LinkedIn dulu (paling relevan), lalu Indeed Indonesia,
    # lalu SEEK (JobStreet). Bila satu board error (mis. belum didukung versi
    # jobspy yang terinstall), error-nya tercatat di attrs["errors"] dan
    # board lain tetap jalan.
    sites = cfg.get("jobspySites", ["linkedin", "indeed", "seek"])
    jobs = []
    for q in cfg["searchQueries"]:
        print(f"Cari via JobSpy {sites}: {q} ...")
        try:
            df = scrape_jobs(
                site_name=sites,
                search_term=q,
                location=cfg.get("location", "Indonesia"),
                country_indeed=cfg.get("countryIndeed", "indonesia"),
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
            # Log per board — 429 LinkedIn terlihat di sini tanpa mematikan run.
            print(f"JobSpy errors untuk '{q}': {errors}")
        if df is None or len(df) == 0:
            continue
        for _, row in df.iterrows():
            url = str(row.get("job_url", "") or "")
            m = re.search(r"/jobs/view/(\d+)", url)
            jid = m.group(1) if m else str(row.get("id", "") or "")
            if not jid:
                continue
            # Gaji terstruktur JobSpy -> string "min - max CUR / interval"
            gaji = ""
            try:
                lo_amt, hi_amt = row.get("min_amount"), row.get("max_amount")
                if lo_amt or hi_amt:
                    cur = str(row.get("currency", "") or "")
                    iv = str(row.get("interval", "") or "")
                    gaji = f"{lo_amt or ''} - {hi_amt or ''} {cur} / {iv}".strip(" -/")
            except Exception:
                gaji = ""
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
                "sumber": str(row.get("site", "") or "jobspy").lower(),
                "gaji_tertera": gaji,
            })
        sleep_random(3, 7)  # jeda acak antar query, hindari 429
    # Dedupe antar query + antar sumber (ID sama dari 2 board = 1 job).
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
    queries = cfg["searchQueries"]
    # Rotasi query (adopsi 2026-12-04, opsional, default MATI): bila
    # queryRotation=true, tiap run hanya menjalankan separuh query
    # (dipilih dari nomor hari), supaya tiap run lebih sedikit request.
    # Dengan 4 run/hari semua query tetap tercakup berkali-kali.
    if cfg.get("queryRotation"):
        half = max(1, len(queries) // 2)
        start = (date.today().toordinal() % 2) * half
        queries = queries[start:start + half] or queries
        print(f"Rotasi query aktif: {len(queries)}/{len(cfg['searchQueries'])} query di run ini: {queries}")
    for q in queries:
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
        if rate_limit_stop():
            print("Stop-on-429: terlalu banyak 429 di run ini — berhenti sopan, lanjut di jadwal berikutnya.")
            break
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
                "sumber": "linkedin",
            })
        sleep_random(cfg.get("searchSleepMinSec", 3), cfg.get("searchSleepMaxSec", 7))
    # Dedupe antar query
    seen_ids, out = set(), []
    for j in jobs:
        if j["id"] not in seen_ids:
            seen_ids.add(j["id"])
            out.append(j)
    print(f"Total unik dari pencarian: {len(out)} job")
    return out

# ---------------------------------------------------------------------------
# SUMBER INDONESIA TAMBAHAN (adopsi 2026-12-04, pola afprayogi/
# ai-internship-search-proto, MIT) — OPSIONAL, default MATI.
# Diverifikasi 2026-12-04 dari tools/offline_scraper.mjs repo tersebut
# (commit 5bb942f, dibaca read-only — endpoint TIDAK dites live):
#   JobStreet: GET https://id.jobstreet.com/id/jobs?keywords=<q>&page=<n>
#     -> HTML, JSON tertanam window.SEEK_APOLLO_DATA, jalur
#     ROOT_QUERY["jobSearchV7..."].results.jobs. Tanpa login/API key.
#     Rawan Cloudflare: header cf-mitigated=challenge / teks "Just a moment"
#     -> dihitung sebagai blokir; berhenti setelah 2 blokir beruntun.
#   Glints: GET https://glints.com/id/opportunities/jobs/explore?keyword=<q>&country=ID
#     -> HTML, JSON tertanam <script id="__NEXT_DATA__">, jalur
#     props.pageProps.initialJobs.jobsInPage. HALAMAN 1 SAJA (halaman 2+
#     diambil client-side via GraphQL internal yang tidak di-reverse).
#     403/429 dihitung; berhenti setelah 2x. Deskripsi hanya via detail.
# Keduanya best-effort: gagal/terblokir -> hasil 0 dari sumber itu saja,
# LinkedIn tetap jalan. Aktifkan via config extraSources (default false).
# ---------------------------------------------------------------------------

_EXTRA_BLOCKS = {"jobstreet": 0, "glints": 0}

def _extract_json_after_marker(text, marker):
    """Ambil objek JSON setelah marker (balanced-brace, string-aware).
    Dipakai untuk window.SEEK_APOLLO_DATA di halaman JobStreet."""
    i = text.find(marker)
    if i < 0:
        return None
    j = text.find("{", i)
    if j < 0:
        return None
    depth, in_str, esc = 0, False, False
    for k in range(j, len(text)):
        c = text[k]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[j:k + 1])
                    except Exception:
                        return None
    return None

def _apollo_resolve(data, node):
    """Resolusi referensi Apollo (__ref) di dalam dict SEEK_APOLLO_DATA."""
    if isinstance(node, dict) and "__ref" in node:
        return data.get(node["__ref"], node)
    return node

def _jobstreet_parse_search(text):
    """Parse halaman pencarian JobStreet -> list job (shape sama seperti guest)."""
    data = _extract_json_after_marker(text, "window.SEEK_APOLLO_DATA")
    if not data:
        return []
    root = data.get("ROOT_QUERY", {}) or {}
    jobs = []
    for key, val in root.items():
        if not key.startswith("jobSearchV7"):
            continue
        results = (val or {}).get("results", {}) or {}
        for entry in results.get("jobs", []) or []:
            job = _apollo_resolve(data, entry)
            if not isinstance(job, dict):
                continue
            jid = str(job.get("id", "") or "")
            if not jid:
                continue
            adv = _apollo_resolve(data, job.get("advertiser", {}) or {})
            loc = _apollo_resolve(data, job.get("location", {}) or {})
            loc_name = ""
            if isinstance(loc, dict):
                disp = loc.get("displayName", {}) or {}
                loc_name = str(disp.get("text", "") or "") if isinstance(disp, dict) else str(disp or "")
            listed = job.get("listedAt", {}) or {}
            salary = job.get("salary", {}) or {}
            gaji = ""
            if isinstance(salary, dict) and (salary.get("min") or salary.get("max")):
                gaji = f"{salary.get('min', '')} - {salary.get('max', '')} {salary.get('currency', '')}".strip(" -")
            work_types = job.get("cjs", {}) or {}
            tipe = ""
            if isinstance(work_types, dict):
                wts = work_types.get("workTypes", []) or []
                if wts and isinstance(wts[0], dict):
                    tipe = str(wts[0].get("name", "") or "")
            jobs.append({
                "id": f"jobstreet:{jid}",
                "title": str(job.get("title", "") or ""),
                "company": str(adv.get("name", "") or "") if isinstance(adv, dict) else "",
                "location": loc_name,
                "postedAt": str(listed.get("dateTimeUtc", "") or "")[:10] if isinstance(listed, dict) else "",
                "url": f"https://id.jobstreet.com/id/job/{jid}",
                "description": str(job.get("abstract", "") or ""),
                "seniorityLevel": "",
                "employmentType": tipe or "Tidak tercantum",
                "applicants": "",
                "sumber": "jobstreet",
                "gaji_tertera": gaji,
            })
    return jobs

def _glints_parse_search(text):
    """Parse halaman pencarian Glints (halaman 1) -> list job."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', text, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except Exception:
        return []
    try:
        jobs_in = data["props"]["pageProps"]["initialJobs"]["jobsInPage"]
    except Exception:
        return []
    jobs = []
    for job in jobs_in or []:
        if not isinstance(job, dict):
            continue
        jid = str(job.get("id", "") or "")
        if not jid:
            continue
        comp = job.get("company", {}) or {}
        loc = job.get("location", {}) or {}
        sal = (job.get("salaries", []) or [{}])[0] or {}
        gaji = ""
        if sal.get("minAmount") or sal.get("maxAmount"):
            gaji = f"{sal.get('minAmount', '')} - {sal.get('maxAmount', '')} {sal.get('CurrencyCode', '')}".strip(" -")
        title = str(job.get("title", "") or "")
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        jobs.append({
            "id": f"glints:{jid}",
            "title": title,
            "company": str(comp.get("name", "") or "") if isinstance(comp, dict) else "",
            "location": str(loc.get("name", "") or "") if isinstance(loc, dict) else "",
            "postedAt": str(job.get("createdAt", "") or "")[:10],
            "url": f"https://glints.com/id/opportunities/jobs/{slug}/{jid}",
            "description": "",
            "seniorityLevel": "",
            "employmentType": "Internship" if job.get("type") == "INTERNSHIP" else "Tidak tercantum",
            "applicants": "",
            "sumber": "glints",
            "gaji_tertera": gaji,
        })
    return jobs

def _extra_get(url, params, source):
    """GET untuk sumber ekstra. Return (teks, terblokir). 403/429 atau
    challenge Cloudflare dihitung; pemanggil berhenti setelah 2 blokir."""
    try:
        r = requests.get(url, params=params, headers=HEADERS, timeout=30)
    except Exception as e:
        print(f"{source}: request gagal ({e})")
        return "", False
    if r.status_code in (403, 429):
        _EXTRA_BLOCKS[source] += 1
        print(f"{source}: HTTP {r.status_code} (blokir ke-{_EXTRA_BLOCKS[source]})")
        return "", True
    if r.status_code != 200:
        print(f"{source}: HTTP {r.status_code}")
        return "", False
    if r.headers.get("cf-mitigated") == "challenge" or "Just a moment" in r.text[:2000]:
        _EXTRA_BLOCKS[source] += 1
        print(f"{source}: tantangan Cloudflare terdeteksi (blokir ke-{_EXTRA_BLOCKS[source]})")
        return "", True
    return r.text, False

def search_jobs_jobstreet(cfg):
    """Fetcher JobStreet (opsional). 1 halaman per query, jeda antar halaman."""
    jobs = []
    for q in cfg["searchQueries"]:
        if _EXTRA_BLOCKS["jobstreet"] >= 2:
            print("JobStreet: berhenti (2x terblokir di run ini).")
            break
        print(f"Cari JobStreet: {q} ...")
        text, _ = _extra_get("https://id.jobstreet.com/id/jobs",
                              {"keywords": q, "page": 1}, "jobstreet")
        if not text:
            continue
        found = _jobstreet_parse_search(text)
        print(f"JobStreet '{q}': {len(found)} job")
        jobs.extend(found)
        sleep_random(2, 4)
    seen_ids, out = set(), []
    for j in jobs:
        if j["id"] not in seen_ids:
            seen_ids.add(j["id"])
            out.append(j)
    return out

def search_jobs_glints(cfg):
    """Fetcher Glints (opsional). Hanya halaman 1 per query — sesuai
    keterbatasan yang didokumentasikan repo afprayogi."""
    jobs = []
    for q in cfg["searchQueries"]:
        if _EXTRA_BLOCKS["glints"] >= 2:
            print("Glints: berhenti (2x terblokir di run ini).")
            break
        print(f"Cari Glints: {q} ...")
        text, _ = _extra_get("https://glints.com/id/opportunities/jobs/explore",
                              {"keyword": q, "country": "ID"}, "glints")
        if not text:
            continue
        found = _glints_parse_search(text)
        print(f"Glints '{q}': {len(found)} job")
        jobs.extend(found)
        sleep_random(2, 4)
    seen_ids, out = set(), []
    for j in jobs:
        if j["id"] not in seen_ids:
            seen_ids.add(j["id"])
            out.append(j)
    return out

def fetch_jobstreet_detail(url):
    """Deskripsi lengkap JobStreet dari <div data-automation='jobAdDetails'>."""
    if not url:
        return ""
    text, _ = _extra_get(url, None, "jobstreet")
    if not text:
        return ""
    soup = BeautifulSoup(text, "html.parser")
    el = soup.select_one('div[data-automation="jobAdDetails"]')
    if not el:
        return ""
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()

def fetch_glints_detail(url):
    """Deskripsi lengkap Glints dari __NEXT_DATA__ (Draft.js blocks -> teks)."""
    if not url:
        return ""
    text, _ = _extra_get(url, None, "glints")
    if not text:
        return ""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', text, re.S)
    if not m:
        return ""
    try:
        data = json.loads(m.group(1))
        desc_json = data["props"]["pageProps"]["initialData"]["data"]["descriptionJsonString"]
        blocks = json.loads(desc_json).get("blocks", [])
        return re.sub(r"\s+", " ", " ".join(b.get("text", "") for b in blocks)).strip()
    except Exception:
        return ""

def fetch_detail_for(job):
    """Dispatcher detail per sumber: LinkedIn pakai fetch_detail lama,
    JobStreet/Glints pakai detail fetcher masing-masing."""
    src = (job.get("sumber") or "linkedin").lower()
    if src == "jobstreet":
        return fetch_jobstreet_detail(job.get("url", "")), ""
    if src == "glints":
        return fetch_glints_detail(job.get("url", "")), ""
    return fetch_detail(str(job.get("id")))

def search_jobs(cfg):
    """Pilih jalur: JobSpy dulu bila USE_JOBSPY=1, kalau kosong/error jatuh
    ke Guest API. Default (tanpa env): Guest API langsung."""
    if os.environ.get("USE_JOBSPY") == "1":
        print("USE_JOBSPY=1 — mencoba JobSpy dulu...")
        jobs = search_jobs_jobspy(cfg)
        if jobs:
            return jobs
        print("JobSpy kosong/gagal — fallback ke Guest API.")
    jobs = search_jobs_guest(cfg)
    # Sumber Indonesia tambahan — HANYA bila diaktifkan di config
    # (extraSources, default false). Best-effort: gagal/terblokir -> 0 job
    # dari sumber itu, LinkedIn tetap jalan.
    extra_cfg = cfg.get("extraSources", {}) or {}
    if extra_cfg.get("jobstreet"):
        try:
            jobs.extend(search_jobs_jobstreet(cfg))
        except Exception as e:
            print(f"JobStreet error (diabaikan): {e}")
    if extra_cfg.get("glints"):
        try:
            jobs.extend(search_jobs_glints(cfg))
        except Exception as e:
            print(f"Glints error (diabaikan): {e}")
    # Dedupe akhir lintas sumber (ID sudah ber-prefix per sumber).
    seen_ids, out = set(), []
    for j in jobs:
        if j["id"] not in seen_ids:
            seen_ids.add(j["id"])
            out.append(j)
    print(f"Total unik semua sumber: {len(out)} job")
    return out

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
                # Kembalikan grup pertama yang terisi (pola bisa punya 2 alternatif).
                for g in m.groups():
                    if g:
                        return g.strip()
                return m.group(0).strip()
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
    # Kata kunci konteks (contract/duration/internship/...) boleh SEBELUM atau
    # SESUDAH angka: "Contract 2 years" dan "6 months internship" sama-sama
    # durasi; tapi "1 year of experience" BUKAN durasi (tanpa kata konteks).
    dur = _first([r"Duration\s*[:\-]?\s*(\d+\s*(?:months?|month|bulan|years?|year|tahun))",
                  r"(?:internship|magang|program|duration|durasi|contract|kontrak|pkwt)\s*[:\-]?\s*(\d+\s*(?:months?|bulan))",
                  r"(\d+\s*(?:months?|bulan))\s+(?:internship|magang|program|duration|durasi|contract|kontrak|pkwt)",
                  r"(?:contract|kontrak|duration|durasi|program|pkwt)\s*[:\-]?\s*(\d+\s*(?:years?|tahun))",
                  r"(\d+\s*(?:years?|tahun))\s+(?:contract|kontrak|duration|durasi|program|pkwt)"])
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

# ---------------------------------------------------------------------------
# FUNNEL PENILAIAN (adopsi 2026-12-04, pola avi-kwok/jobhunt):
# saringan MURAH dulu — dari data kartu pencarian saja, tanpa request baru —
# sebelum proses MAHAL (fetch detail + scoring penuh). Tujuannya: sebagian
# besar lowongan gugur sebelum detail fetch, jadi lebih sedikit request ke
# LinkedIn dan lebih sedikit 429. Yang dicek di sini hanya yang bisa
# diputuskan dari judul + tanggal posting; TIDAK ada penolakan berdasarkan
# lokasi (lokasi di luar daftar preferensi tetap boleh lolos — contoh nyata:
# Dotnet Developer MSBU di Sumbawa Besar, skor 87).
# ---------------------------------------------------------------------------

def _posted_age_hours(posted):
    """Perkiraan umur posting dalam jam dari nilai postedAt kartu LinkedIn.
    Mengembalikan None bila tidak bisa diparse (maka lolos — jangan menolak
    job hanya karena tanggalnya tidak terbaca)."""
    if not posted:
        return None
    s = str(posted).strip()
    # Format tanggal ISO: 2026-12-03 / 2026-12-03T10:00:00
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
            return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600)
        except ValueError:
            return None
    # Format relatif Inggris/Indonesia: "2 hours ago", "1 day ago", "3 hari lalu"
    m = re.match(r"(\d+)\s*(hour|hours|jam|day|days|hari|week|weeks|minggu)", s, re.I)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        mult = {"hour": 1, "hours": 1, "jam": 1, "day": 24, "days": 24,
                "hari": 24, "week": 168, "weeks": 168, "minggu": 168}[unit]
        return n * mult
    return None

def prefilter_job(job, cfg):
    """Saringan murah sebelum fetch detail. Return (lolos, alasan_tolak).
    Aturan: (1) judul mengandung kata hard-exclude -> tolak; (2) umur posting
    > freshnessMaxHours (default 48 jam) -> tolak. Selain itu lolos."""
    title = (job.get("title") or "").lower()
    for kw in cfg.get("hardExcludeKeywords", []):
        if kw.lower() in title:
            return False, f"judul mengandung '{kw}'"
    max_age = cfg.get("freshnessMaxHours", 48)
    age = _posted_age_hours(job.get("postedAt"))
    if age is not None and age > max_age:
        return False, f"posting sudah {age:.0f} jam (> {max_age} jam)"
    return True, ""

# ---------------------------------------------------------------------------
# EKSTRAKSI KEBUTUHAN TERSTRUKTUR (adopsi 2026-12-04, pola afprayogi /
# ai-job-search rubric) — DIBANGUN DI ATAS extract_requirements yang sudah
# ada (perbaikan 2026-12-04, commit d0ba79d). Fungsi lama TIDAK diubah:
# extract_requirements_structured memanggilnya, lalu mengkategorikan tiap
# kalimat: wajib / nice-to-have / pengalaman / pendidikan / umum, plus
# parse syarat pengalaman (tahun) dan pendidikan minimal.
# ---------------------------------------------------------------------------

def extract_requirements_structured(description):
    """Return dict: {wajib, nice, pengalaman, pendidikan, umum,
    pengalaman_tahun, pendidikan_min}. Semua list berisi kalimat dari
    extract_requirements(); pengalaman_tahun mis. '0' (fresh graduate),
    'min 3', atau ''; pendidikan_min mis. 'S1 Informatika' atau ''."""
    # max_items=20 (bukan 8): kalimat pendidikan/pengalaman sering muncul
    # SETELAH 8 kalimat pertama (mis. UAT Tester AMK: Bachelor's degree ada
    # di kalimat ke-9) — kategorisasi butuh melihat lebih banyak kalimat.
    # Daftar tampil di laporan tetap memakai extract_requirements() default.
    reqs = extract_requirements(description or "", max_items=20)
    out = {"wajib": [], "nice": [], "pengalaman": [], "pendidikan": [],
           "umum": [], "pengalaman_tahun": "", "pendidikan_min": ""}
    for r in reqs:
        low = r.lower()
        if re.search(r"bachelor|degree|sarjana|\bs1\b|\bd3\b|\bd4\b|master|\bs2\b|pendidikan", low):
            out["pendidikan"].append(r)
        elif re.search(r"experience|pengalaman|\byear|tahun|fresh graduate", low):
            out["pengalaman"].append(r)
        elif re.search(r"familiar|plus|nilai tambah|preferred|nice to have|advantage|diutamakan", low):
            out["nice"].append(r)
        elif re.search(r"must|required|wajib|mandatory|minimum|strong|solid", low):
            out["wajib"].append(r)
        else:
            out["umum"].append(r)
    desc = description or ""
    # Syarat pengalaman: "min. 3 years", "2+ tahun", "0-1 tahun", "fresh graduate"
    if re.search(r"fresh graduate|no experience|tanpa pengalaman", desc, re.I):
        out["pengalaman_tahun"] = "0"
    else:
        m = re.search(r"(\d+)\s*(?:\+|\s*-\s*\d+)?\s*(?:years?|tahun)", desc, re.I)
        if m:
            out["pengalaman_tahun"] = f"min {m.group(1)}"
    # Syarat pendidikan: "Bachelor's degree in Computer Science", "S1 Informatika"
    # Apostrof bisa ' (U+0027) atau \u2019 (keriting, umum dari LinkedIn).
    m = re.search(r"(Bachelor['\u2019]?s(?:\s+degree)?(?:\s+(?:in|of)\s+[A-Za-z][A-Za-z &]{2,30})?|\bS1\b\s+[A-Za-z][A-Za-z ]{2,30}|\bD3\b\s+[A-Za-z][A-Za-z ]{2,30}|Sarjana\s+[A-Za-z][A-Za-z ]{2,30})", desc, re.I)
    if m:
        out["pendidikan_min"] = re.sub(r"\s+", " ", m.group(1)).strip()
    return out

# ---------------------------------------------------------------------------
# PENCOCOKAN CV GRATIS (adopsi 2026-12-04, pola autopilot-jobhunt / jobbot)
# — skor berbasis kata kunci/skill, TANPA dependensi berat (tanpa torch,
# tanpa embeddings lokal, tanpa API berbayar). Hanya jalan bila
# cv_profile.json ada DAN terisi (filled=true + skills tidak kosong);
# bila tidak, fungsi mengembalikan None dan run tetap jalan normal.
# JANGAN mengarang CV: template cv_profile.json berisi contoh yang
# jelas-jelas contoh dan filled=false.
# ---------------------------------------------------------------------------

def load_cv_profile(path="cv_profile.json"):
    """Baca profil CV. Return dict profil atau None bila file tidak ada,
    belum diisi (filled=false), atau skills kosong."""
    p = Path(path)
    if not p.exists():
        return None
    try:
        prof = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"cv_profile.json tidak bisa dibaca ({e}) — pencocokan CV dimatikan.")
        return None
    if not prof.get("filled"):
        return None
    if not prof.get("skills"):
        return None
    return prof

def match_cv(job, profile):
    """Skor kecocokan CV 0-100 (keyword/skill): 60% overlap skill profil
    dengan judul+deskripsi, 25% peran target ada di judul, 15% kecocokan
    pengalaman (syarat tahun lowongan <= pengalaman profil). Return
    (skor, skill_cocok_list)."""
    text = f"{job.get('title','')} {job.get('description','')}".lower()
    skills = [s for s in profile.get("skills", []) if s]
    matched = [s for s in skills if s.lower() in text]
    skill_part = (len(matched) / len(skills) * 60) if skills else 0
    role_part = 0
    for role in profile.get("target_roles", []) or []:
        words = [w for w in re.split(r"[^A-Za-z]+", role.lower()) if len(w) > 2]
        if words and all(w in (job.get("title") or "").lower() for w in words):
            role_part = 25
            break
    exp_part = 15
    req = job.get("_req_struct", {}) or {}
    my_exp = profile.get("pengalaman_tahun", 0) or 0
    m = re.search(r"min (\d+)", req.get("pengalaman_tahun", "") or "")
    if m and my_exp < int(m.group(1)):
        exp_part = max(0, 15 - (int(m.group(1)) - my_exp) * 5)
    score = int(round(skill_part + role_part + exp_part))
    return max(0, min(100, score)), matched

def score_job(job, cfg):
    """Skor HR 0-100. Adopsi 2026-12-04: skor dipecah jadi SUB-SKOR yang
    terlihat di laporan/CSV ("dasar 50 | skill 18 | lokasi 5 | level 8")
    ala afprayogi — bukan satu angka saja. Aritmetika total TIDAK berubah
    dari versi sebelumnya (dasar 50 + must-have 5 + nice-to-have 3 + lokasi
    5 + entry 8, clamp 0-100); sub-skor hanya merincikan komponennya.
    Return (score, reasons, matched, missing, subscores)."""
    text = f"{job.get('title','')} {job.get('description','')}".lower()
    title = job.get("title", "").lower()
    score, reasons, matched, missing = 50, [], [], []
    skill_bonus = 0
    for skill in cfg.get("mustHaveSkills", []):
        if skill.lower() in text:
            score += 5; skill_bonus += 5; matched.append(skill)
        else:
            missing.append(skill)
    for skill in cfg.get("niceToHaveSkills", []):
        if skill.lower() in text:
            score += 3; skill_bonus += 3; matched.append(skill)
    for kw in cfg.get("hardExcludeKeywords", []):
        if kw.lower() in title:
            return 0, [f"Ditolak: judul mengandung '{kw}'"], matched, missing, {"dasar": 0, "skill": 0, "lokasi": 0, "level": 0}
    loc = (job.get("location") or "").lower()
    loc_bonus = 0
    if any(p.lower() in loc for p in cfg.get("locationPreference", [])):
        score += 5; loc_bonus = 5; reasons.append(f"Lokasi cocok: {job.get('location')}")
    lvl_bonus = 0
    if "entry" in str(job.get("seniorityLevel") or "").lower():
        score += 8; lvl_bonus = 8; reasons.append("Level entry — cocok untuk fresh graduate / junior")
    score = max(0, min(100, score))
    if matched:
        reasons.append(f"Skill cocok: {', '.join(matched[:6])}")
    if missing:
        reasons.append(f"Belum terlihat: {', '.join(missing[:4])}")
    subscores = {"dasar": 50, "skill": skill_bonus, "lokasi": loc_bonus, "level": lvl_bonus}
    return score, reasons, matched, missing, subscores

def format_subscores(sub):
    """'dasar 50 | skill 18 | lokasi 5 | level 8' — untuk laporan + CSV."""
    return " | ".join(f"{k} {sub.get(k, 0)}" for k in ("dasar", "skill", "lokasi", "level"))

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

def _cmd_seed(csv_path):
    """Mode --seed (adopsi 2026-12-04, pola avi-kwok): isi seen_jobs.json
    dari job_id yang sudah ada di jobs_database.csv — tanpa network sama
    sekali. Berguna untuk sinkron dedupe (mis. setelah repo GitHub dibuat
    dari CSV lama) supaya run pertama tidak membanjiri Telegram dengan
    lowongan yang sebenarnya sudah tercatat."""
    import csv as _csv
    ids = set()
    src = Path(csv_path)
    if src.exists():
        with open(src, newline="", encoding="utf-8") as f:
            for row in _csv.DictReader(f):
                if row.get("job_id"):
                    ids.add(str(row["job_id"]))
    seen = load_seen()
    before = len(seen)
    seen |= ids
    SEEN_PATH.write_text(json.dumps(sorted(seen), indent=2), encoding="utf-8")
    print(f"--seed: {len(ids)} ID dibaca dari {csv_path}; {len(seen) - before} baru ditambahkan ke seen_jobs.json (total {len(seen)}).")
    return 0

def _run(cfg, stats, profile):
    """Satu run pencarian + screening. Dipisah dari main() supaya main()
    bisa mengirim heartbeat gagal bila _run melempar exception."""
    seen = load_seen()
    jobs = search_jobs(cfg)
    stats["dicari"] = len(jobs)
    new_jobs, scored = [], []
    max_detail = int(cfg.get("maxDetailFetchesPerRun", 60))  # 0 = tanpa batas
    detail_count = 0
    for job in jobs:
        jid = str(job.get("id"))
        if not jid or jid in seen:
            continue
        # FUNNEL (murah dulu): tolak dari judul/tanggal SEBELUM fetch detail.
        keep, why = prefilter_job(job, cfg)
        if not keep:
            stats["prefilter_tolak"] += 1
            seen.add(jid)  # judul senior / posting tua tidak akan jadi junior
            continue
        if max_detail and detail_count >= max_detail:
            print(f"Batas detail fetch tercapai ({max_detail}) — sisa job dibiarkan untuk run berikutnya.")
            break
        seen.add(jid)
        # Job dari JobSpy kadang sudah membawa deskripsi; kalau ada, pakai itu
        # dan jangan ambil detail lagi (hemat request = hemat 429).
        # PENGECUALIAN: JobStreet hanya memberi teaser ~200 karakter di hasil
        # pencarian (dan Glints kosong) — deskripsi sependek itu tidak cukup
        # untuk scoring/kebutuhan, jadi ambil detail lengkapnya juga.
        desc = job.get("description") or ""
        detail_html = ""
        if not desc or (job.get("sumber") in ("jobstreet", "glints") and len(desc) < 500):
            desc, detail_html = fetch_detail_for(job)
            detail_count += 1
            stats["detail_fetch"] = detail_count
            if rate_limit_stop():
                stats["rate_limit_stop"] = True
                print("Stop-on-429: berhenti sopan setelah fetch detail — lanjut di jadwal berikutnya.")
                break
            sleep_random(cfg.get("detailSleepMinSec", 3), cfg.get("detailSleepMaxSec", 7))
        job["description"] = desc
        fields = parse_detail_fields(desc, detail_html)
        job["employmentType"] = job.get("employmentType") or fields["employmentType"] or "Tidak tercantum"
        # Level: dari halaman detail / JobSpy bila ada; kalau tidak ada, jujur
        # katakan sumbernya filter pencarian entry level (f_E=2), bukan klaim LinkedIn.
        job["seniorityLevel"] = job.get("seniorityLevel") or fields["seniorityLevel"] or "Entry level (filter pencarian)"
        job["mode_kerja"] = fields["mode_kerja"]
        job["durasi"] = fields["durasi"]
        job["gaji_tertera"] = job.get("gaji_tertera") or fields["gaji_tertera"]
        job["applicants"] = fields["jumlah_pelamar"]
        job["sumber"] = job.get("sumber") or "linkedin"
        score, reasons, matched, missing, subscores = score_job(job, cfg)
        job["_score"] = score
        job["_reasons"] = reasons
        job["_subscores"] = subscores
        job["_requirements"] = extract_requirements(job.get("description", ""))
        job["_req_struct"] = extract_requirements_structured(job.get("description", ""))
        job["_skor_cv"] = ""
        new_jobs.append(job)
        if score >= cfg.get("minScore", 60):
            scored.append(job)
    stats["baru"] = len(new_jobs)
    stats["lolos"] = len(scored)
    SEEN_PATH.write_text(json.dumps(sorted(seen), indent=2), encoding="utf-8")
    # Pencocokan CV — hanya untuk N job teratas (hemat; tanpa API berbayar).
    if profile and scored:
        top_n = int(cfg.get("cvTopN", 10))
        for job in sorted(scored, key=lambda x: x["_score"], reverse=True)[:top_n]:
            cv_score, cv_matched = match_cv(job, profile)
            job["_skor_cv"] = cv_score
            job["_cv_matched"] = cv_matched
        print(f"Pencocokan CV selesai untuk {min(top_n, len(scored))} job teratas.")
    NEW_PATH.write_text(json.dumps(scored, indent=2, ensure_ascii=False), encoding="utf-8")
    # Database spreadsheet (CSV): append-only, dedupe by job_id.
    # Kolom status/tanggal_lamar/catatan TIDAK pernah ditimpa — itu milik user.
    import csv as _csv, datetime as _dt
    _existing = set()
    if DB_PATH.exists():
        # Migrasi skema: bila header file lama belum sama dengan DB_HEADER
        # (mis. 15 kolom sebelum upgrade 2026-12-04, atau 21 kolom sebelum
        # adopsi 2026-12-04), tulis ulang file dengan header baru — nilai
        # lama dipetakan per nama kolom, kolom baru dikosongkan, kolom
        # manual user (status/tanggal_lamar/catatan) dipertahankan.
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
            _rs = _job.get("_req_struct", {}) or {}
            _w.writerow([_jid, _today, _job.get("title"), _job.get("company"), _job.get("location"),
                         _job.get("employmentType"), _job.get("seniorityLevel"), _job.get("_score"),
                         ", ".join(_matched), "", " | ".join(_job.get("_requirements", [])[:5]),
                         _job.get("url"), "Belum dilamar", "", "",
                         _job.get("description", ""), _job.get("postedAt", ""),
                         _job.get("mode_kerja", ""), _job.get("durasi", ""),
                         _job.get("gaji_tertera", ""), _job.get("applicants", ""),
                         _job.get("sumber", ""), format_subscores(_job.get("_subscores", {})),
                         _rs.get("pengalaman_tahun", ""), _rs.get("pendidikan_min", ""),
                         _job.get("_skor_cv", "")])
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
            ("Gaji", job.get("gaji_tertera")), ("Pelamar", job.get("applicants")),
            ("Sumber", job.get("sumber"))] if v)
        if _extra:
            lines.append(f"- **Info lain:** {_extra}")
        lines.append(f"- **Diposting:** {job.get('postedAt') or 'tidak tercantum'}")
        lines.append(f"- **Skor HR:** {job['_score']}/100 — {'; '.join(job['_reasons'])}")
        lines.append(f"- **Sub-skor:** {format_subscores(job.get('_subscores', {}))}")
        if job.get("_skor_cv") != "":
            _cm = ", ".join(job.get("_cv_matched", [])[:4])
            lines.append(f"- **Skor CV:** {job['_skor_cv']}/100" + (f" (cocok: {_cm})" if _cm else ""))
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
        if job.get("_skor_cv") != "":
            msg += f"📄 Skor CV: {job['_skor_cv']}/100\n"
        if job["_requirements"]:
            msg += "Kebutuhan:\n" + "\n".join(f"• {r}" for r in job["_requirements"][:5]) + "\n"
        msg += f"🔗 {job.get('url')}"
        send_telegram(msg)

def main():
    global _STOP_AFTER_429
    parser = argparse.ArgumentParser(description="LinkedIn Job Alert — cari lowongan junior Indonesia (gratis, tanpa login).")
    parser.add_argument("--seed", action="store_true",
                        help="Isi seen_jobs.json dari job_id di jobs_database.csv (tanpa network), lalu keluar.")
    parser.add_argument("--seed-from", default="",
                        help="CSV sumber untuk --seed (default: jobs_database.csv).")
    args = parser.parse_args()
    if args.seed:
        return _cmd_seed(args.seed_from or str(DB_PATH))
    cfg = load_config()
    _STOP_AFTER_429 = int(cfg.get("stopOn429After", 2))
    stats = {"dicari": 0, "prefilter_tolak": 0, "detail_fetch": 0, "baru": 0,
             "lolos": 0, "rate_limit_stop": False}
    profile = load_cv_profile(cfg.get("cvProfilePath", "cv_profile.json"))
    if profile:
        print(f"Profil CV dimuat ({len(profile.get('skills', []))} skill, target: {profile.get('target_roles', [])}) — pencocokan CV aktif untuk {cfg.get('cvTopN', 10)} job teratas.")
    else:
        print("Profil CV belum diisi (cv_profile.json) — pencocokan CV di-SKIP.")
    try:
        _run(cfg, stats, profile)
    except Exception as e:
        # HEARTBEAT GAGAL (adopsi 2026-12-04, pola avi-kwok): Telegram HANYA
        # saat run gagal — jangan spam tiap run sukses. Diam = run sehat.
        print(f"RUN GAGAL: {e}")
        send_telegram(f"⚠️ Job alert GAGAL di run ini: {e}\nCek log GitHub Actions untuk detail; jadwal berikutnya tetap jalan.")
        raise SystemExit(1)
    if stats.get("rate_limit_stop"):
        send_telegram("⚠️ Job alert: run berhenti lebih awal karena LinkedIn membatasi (429). Sebagian lowongan belum diproses; jadwal berikutnya yang melanjutkan.")
    elif stats["dicari"] == 0 and _RATE_LIMIT_EVENTS > 0:
        send_telegram("⚠️ Job alert: 0 lowongan ditemukan dan ada 429 dari LinkedIn. Cek log Actions; jadwal berikutnya tetap jalan.")
    print(f"RINGKASAN RUN: dicari={stats['dicari']} prefilter_tolak={stats['prefilter_tolak']} "
          f"detail_fetch={stats['detail_fetch']} baru={stats['baru']} lolos={stats['lolos']} "
          f"event_429={_RATE_LIMIT_EVENTS} rate_limit_stop={stats['rate_limit_stop']}")

if __name__ == "__main__":
    main()
