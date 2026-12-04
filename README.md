# LinkedIn Job Alert — GitHub v2 (JobSpy MIT)

**Fase 1: Indonesia, Junior dulu. Luar negeri = plan lanjutan, belum aktif.**
**Versi GRATIS — tanpa Apify. Rp0/bulan. Jalan 4x sehari di GitHub Actions.**

```
GitHub Actions (gratis, 2.000 menit/bulan), 08.00 / 12.00 / 16.00 / 20.00 WIB
        ↓
Pencarian: LinkedIn Guest API (default) / JobSpy multi-sumber (opsional)
        + JobStreet & Glints (opsional, default mati)
        ↓
Funnel murah-dulu: prefilter judul/tanggal SEBELUM fetch detail
        ↓
Screening HR di job_alert.py (skor 0–100 + sub-skor, min. 60)
        + pencocokan CV (hanya bila cv_profile.json terisi)
        ↓
Database jobs_database.csv (26 kolom) + jobs_report.md + jobs_dashboard.html
        ↓ (opsional)
Telegram Bot (gratis) — hanya bila Secrets diisi; heartbeat HANYA saat run gagal
```

## Repo dasar & lisensi MIT

Repo ini memakai **[speedyapply/JobSpy](https://github.com/speedyapply/JobSpy)** sebagai repo dasar berlisensi MIT — library Python (`pip install python-jobspy`) yang mengambil lowongan dari LinkedIn, Indeed, ZipRecruiter, Glassdoor, SEEK, dan lain-lain. Lisensi aslinya (MIT, Copyright (c) 2023 Cullen Watson) disalin apa adanya di file [LICENSE](LICENSE), dan kode workflow/scoring/database di repo ini juga dirilis di bawah lisensi MIT yang sama.

Inspirasi tambahan (bukan dasar kode): [afprayogi/ai-internship-search-proto](https://github.com/afprayogi/ai-internship-search-proto) (MIT) — asisten pencarian magang Indonesia yang juga memakai endpoint guest LinkedIn tanpa login, lengkap dengan skor kecocokan.

## Dua jalur pencarian — baca ini dulu (jujur)

Ada dua jalur pencarian di `job_alert.py`. Yang dipakai tergantung environment variable `USE_JOBSPY`:

| Jalur | Cara | Status |
|---|---|---|
| **Guest API (default, `USE_JOBSPY` tidak diisi / `"0"`)** | Endpoint publik LinkedIn `jobs-guest/jobs/api/seeMoreJobPostings/search` + `jobPosting/<id>`, tanpa login | **Terbukti jalan.** 2026-12-03 15:44 WIB: HTTP 200, 10 job unik per halaman. 2026-12-04 ~02:02 WIB: 1 query + filter Easy Apply = 10 job unik (sempat 1x 429, pulih setelah retry 20 detik). |
| **JobSpy (opsional, `USE_JOBSPY=1`)** | `jobspy.scrape_jobs(site_name=["linkedin", "indeed", "seek"], country_indeed="indonesia", hours_old=24, ...)` dari library MIT di atas — multi-sumber (adopsi 2026-12-04): LinkedIn + Indeed Indonesia + SEEK. Error per board dibaca dari `df.attrs["errors"]` dan dicatat di log. | **Belum terbukti jalan tanpa proxy.** Test langsung 2026-12-04 02:15 WIB dari mesin lokal: 0 job, error `response status code 429 (blocked: use a proxy)`. Bila JobSpy kosong/gagal, script otomatis jatuh kembali ke Guest API — jadi mengaktifkan ini tidak pernah membuat hasil jadi 0. Di GitHub Actions (IP berbeda) JobSpy mungkin jalan; jangan mengklaim begitu sebelum mengetesnya di Actions. |

Kenapa Guest API jadi default padahal repo dasarnya JobSpy? Karena JobSpy sendiri di README-nya menulis: *"LinkedIn rate limits bursts of requests with a 429... Use proxies for larger searches."* Tanpa proxy, jalur itu kalah dari Guest API yang punya retry + jeda. JobSpy tetap ada di kode sebagai jalur alternatif yang sah (dan berguna bila suatu hari proxy tersedia), bukan sekadar nama di README.

## Peringatan jujur soal rate-limit 429

LinkedIn membatasi akses otomatis ke halaman publiknya. Gejala yang sudah benar-benar terjadi:

- 2026-12-03 siang: 7x HTTP 429 saat ambil detail berturut-turut (jeda 1 detik — terlalu cepat).
- 2026-12-03 ~16:22 WIB: run ulang timeout karena 429 beruntun dari IP mesin lokal.
- 2026-12-04 ~02:02 WIB: 1x 429, pulih setelah retry 20 detik.
- 2026-12-04 02:15 WIB: JobSpy LinkedIn 429, 0 job (tanpa proxy).

Yang sudah dilakukan script (paket anti-429, adopsi 2026-12-04):
- Retry 3x dengan jeda 20/40/60 detik untuk 429, lalu **stop-on-429**: bila 429 sudah 2x dalam satu run (`stopOn429After`, default 2), run berhenti sopan dan jadwal berikutnya yang melanjutkan — jangan paksa retry berkali-kali.
- **Jeda acak 3–7 detik** antar query pencarian dan antar fetch detail (`searchSleepMinSec/MaxSec`, `detailSleepMinSec/MaxSec` di config) — pola request yang kurang robotik.
- **Funnel**: judul senior / posting >48 jam ditolak SEBELUM fetch detail, jadi lebih sedikit request.
- **Batas detail fetch** per run (`maxDetailFetchesPerRun`, default 60); sisa job dibiarkan untuk run berikutnya, bukan dipaksa habis.
- **Rotasi query** (opsional, `queryRotation: false` default): bila `true`, tiap run hanya menjalankan separuh query (dipilih dari nomor hari) — dengan 4 run/hari semua query tetap tercakup.
- Kalau di GitHub Actions tetap sering 429: turunkan jadwal jadi 2x sehari, kurangi `searchQueries`, atau isi proxy untuk JobSpy (`proxies` di `scrape_jobs`). Jangan dipaksa jalan tiap 5 menit — itu cara tercepat kena blokir.

Catatan hukum: akses otomatis ke halaman publik LinkedIn dapat bertentangan dengan User Agreement LinkedIn. Pakai repo ini untuk keperluan pribadi, dengan volume wajar.

## Cara pasang

### 1. Buat repo GitHub baru

Repo ini **belum dibuat** — paket ini hanya file siap upload. Yang membuat repo harus pemilik akun GitHub (Muse tidak punya login GitHub di mesin ini).

1. Di GitHub, buat repo kosong baru, misal `linkedin-job-alert` (Public atau Private bebas, jangan centang "Add README").
2. Upload semua file di folder ini — termasuk folder tersembunyi `.github/workflows/` — lewat tombol "uploading an existing file", atau `git push` dari lokal:
   ```bash
   git init
   git add .
   git commit -m "LinkedIn Job Alert v2 (JobSpy MIT)"
   git branch -M main
   git remote add origin https://github.com/<username>/linkedin-job-alert.git
   git push -u origin main
   ```

### 2. Telegram — OPSIONAL (bukan wajib)

Bila Secrets tidak diisi, workflow tetap jalan dan hasilnya tersimpan di repo (`jobs_report.md`, `jobs_database.csv`). Telegram hanya tambahan.

1. Chat @BotFather di Telegram → `/newbot` → copy token bot.
2. Chat bot barumu sekali (`/start`), lalu buka `https://api.telegram.org/bot<TOKEN>/getUpdates` untuk lihat `chat.id` kamu.
3. Tambah 2 secret di GitHub (Settings → Secrets and variables → Actions):
   - `TELEGRAM_BOT_TOKEN` = token dari BotFather
   - `TELEGRAM_CHAT_ID` = angka chat.id tadi
4. Jangan paste token apa pun di chat / di file repo — masukkan langsung di GitHub Secrets.

### 3. `config.json` — sudah di-set Fase 1 (Indonesia, Junior)

- `searchQueries`: Junior Backend Developer, Junior Frontend Developer, Junior Full Stack Developer, Junior Data Analyst, Junior Software Engineer, Junior QA Engineer
- `location`: `"Indonesia"`, prefer Jakarta / Bandung / Surabaya / Yogyakarta / Tangerang / Bekasi / Remote / Hybrid
- `level`: `"junior"` — judul mengandung senior / lead / principal / manager / architect langsung ditolak
- `datePosted`: `"day"` = 24 jam terakhir (`f_TPR=r86400`)
- `easyApplyOnly`: `false` — SEMUA lowongan masuk, termasuk yang lamarnya lewat website perusahaan lain (bukan cuma "Melamar Mudah")
- `mustHaveSkills`: JavaScript, Python, SQL, Git, HTML, CSS
- `niceToHaveSkills`: React, PostgreSQL, Docker, REST API, TypeScript
- `minScore`: 60 — cuma skor ≥60 yang masuk laporan & database
- `jobspySites`: `["linkedin", "indeed", "seek"]` + `countryIndeed: "indonesia"` — dipakai hanya bila `USE_JOBSPY=1`
- `freshnessMaxHours`: 48 — posting lebih tua dari ini ditolak funnel sebelum fetch detail
- `maxDetailFetchesPerRun`: 60 — batas fetch detail per run (0 = tanpa batas)
- `searchSleepMinSec` / `searchSleepMaxSec` / `detailSleepMinSec` / `detailSleepMaxSec`: 3–7 — jeda acak anti-429
- `stopOn429After`: 2 — berhenti sopan setelah 2 event 429 dalam satu run
- `queryRotation`: `false` — bila `true`, tiap run hanya menjalankan separuh query
- `extraSources`: `{"jobstreet": false, "glints": false}` — sumber tambahan (lihat di bawah); default mati
- `cvTopN`: 10 — pencocokan CV hanya untuk 10 job teratas per run
- `cvProfilePath`: `"cv_profile.json"` — profil CV (lihat "Pencocokan CV")
- `heartbeatOnFailureOnly`: `true` — Telegram hanya saat run gagal
- `plan`: `"Fase 1 — Indonesia, Junior dulu. Luar negeri = plan lanjutan, belum aktif."`

### 4. Aktifkan + test

1. Tab Actions → pilih `LinkedIn Job Alert` → Run workflow (tombol manual).
2. Cek log: harus ada baris `Total unik dari pencarian: ... job`.
3. Cek file `jobs_report.md` dan `jobs_database.csv` yang ter-commit otomatis.
4. Jadwal otomatis: 08.00, 12.00, 16.00, 20.00 WIB (cron UTC `0 1,5,9,13 * * *`).

## Skema database — `jobs_database.csv` (26 kolom — 21 lama + 5 baru dari adopsi 2026-12-04; file lama dimigrasi otomatis per nama kolom, kolom manual aman)

Satu baris = satu lowongan, `job_id` unik (dedupe). Kolom `status`, `tanggal_lamar`, `catatan` adalah milikmu — **script tidak pernah menimpa ketiganya**, jadi aman diisi manual.

| # | Kolom | Isi |
|---|---|---|
| 1 | `job_id` | ID LinkedIn (dari URL `/jobs/view/<id>`) |
| 2 | `tanggal_ditemukan` | Tanggal pertama kali ditemukan (YYYY-MM-DD) |
| 3 | `judul` | Judul lowongan |
| 4 | `perusahaan` | Nama perusahaan |
| 5 | `lokasi` | Lokasi dari LinkedIn |
| 6 | `tipe` | Full-time / Part-time / Contract / dst. — dari halaman detail; `"Tidak tercantum"` bila tidak ada |
| 7 | `level` | Level senioritas; `"Entry level (filter pencarian)"` bila tidak ada di detail (pencarian memang difilter entry level) |
| 8 | `skor` | Skor HR 0–100 |
| 9 | `skill_cocok` | Skill dari config yang ditemukan di judul/deskripsi |
| 10 | `skill_belum_terlihat` | Skill wajib yang tidak ditemukan |
| 11 | `kebutuhan` | Ringkasan kebutuhan (maks. 5 kalimat) |
| 12 | `link` | Link LinkedIn lowongan |
| 13 | `status` | **Manual:** Belum dilamar / Sudah dilamar / Interview / Ditolak / dst. |
| 14 | `tanggal_lamar` | **Manual:** tanggal melamar |
| 15 | `catatan` | **Manual:** catatan pribadi |
| 16 | `deskripsi_lengkap` | Deskripsi utuh dari LinkedIn — bahan baku skor kesesuaian CV di website nanti |
| 17 | `tanggal_posting` | Tanggal posting dari LinkedIn (atribut `datetime`); kosong bila tidak terbaca |
| 18 | `mode_kerja` | Remote / Hybrid / On-site (dari deskripsi); kosong bila tidak tercantum |
| 19 | `durasi` | Mis. "6 months" / "6 bulan" (dari deskripsi); kosong bila tidak tercantum |
| 20 | `gaji_tertera` | Hanya bila tercantum eksplisit (Rp/IDR/$); kosong = tidak tercantum, bukan 0 |
| 21 | `jumlah_pelamar` | Jumlah pelamar bila tercantum di detail; kosong bila tidak ada |
| 22 | `sumber` | Sumber lowongan: `linkedin` / `indeed` / `seek` / `jobstreet` / `glints` |
| 23 | `sub_skor` | Rincian skor: `"dasar 50 \| skill 18 \| lokasi 5 \| level 8"` |
| 24 | `pengalaman_tahun` | Syarat pengalaman dari deskripsi: `"0"` (fresh graduate), `"min 3"`, atau kosong |
| 25 | `pendidikan` | Syarat pendidikan: `"Bachelor's degree in Computer Science"`, atau kosong |
| 26 | `skor_cv` | Skor kecocokan CV 0–100; kosong bila `cv_profile.json` belum diisi |

Isi awal: 13 lowongan dari test 2026-12-03 15:44 WIB (2 query pertama). Untuk 13 baris lama ini, `deskripsi_lengkap` hanya berisi ringkasan + catatan — deskripsi utuh tidak tersimpan dari test awal; job baru menyimpan deskripsi lengkap.

## Adopsi 2026-12-04 — dari evaluasi 12 repo open-source

Delapan rekomendasi dari halaman evaluasi "Evaluasi Adopsi Proyek Job Alert" (riset 2026-12-04) diterapkan ke repo ini. Ringkasnya:

### 1. Funnel murah-dulu (pola avi-kwok/jobhunt)
Sebelum fetch detail (mahal — 1 request per job), script menyaring dari data kartu pencarian saja: judul mengandung kata hard-exclude (senior/lead/manager/…) → tolak; posting lebih tua dari `freshnessMaxHours` (48 jam) → tolak. Lokasi di luar daftar preferensi TIDAK ditolak di funnel (contoh nyata: Dotnet Developer MSBU di Sumbawa Besar, skor 87). Job yang ditolak funnel tetap dicatat di `seen_jobs.json` supaya tidak diproses ulang tiap run.

### 2. Kebutuhan terstruktur + sub-skor (pola afprayogi)
`extract_requirements()` lama TIDAK diubah (perbaikan 2026-12-04, commit d0ba79d). Di atasnya, `extract_requirements_structured()` mengkategorikan tiap kalimat kebutuhan jadi wajib / nice-to-have / pengalaman / pendidikan / umum, plus parse syarat pengalaman (`"min 3"`, `"0"` untuk fresh graduate) dan pendidikan minimal — disimpan di kolom CSV 24–25. Skor juga dipecah jadi sub-skor yang terlihat di laporan dan CSV: `dasar 50 | skill … | lokasi … | level …`. Aritmetika total skor TIDAK berubah.

### 3. JobSpy multi-sumber
Lihat tabel "Dua jalur pencarian" di atas: bila `USE_JOBSPY=1`, JobSpy kini mencari LinkedIn + Indeed (Indonesia) + SEEK sekaligus, `hours_old=24`, gaji terstruktur dipetakan ke `gaji_tertera`, error per board dicatat dari `attrs["errors"]`. Guest API tetap default; JobSpy tidak pernah wajib.

### 4. Paket anti-429
Lihat "Peringatan jujur soal rate-limit 429" di atas: jeda acak 3–7 detik, stop-on-429, batas detail fetch, rotasi query opsional.

### 5. Sumber Indonesia tambahan: JobStreet & Glints (opsional, default MATI)
Diaktifkan lewat `config.json` → `extraSources`: `{"jobstreet": true}` dan/atau `{"glints": true}`. Endpoint diverifikasi dari kode repo MIT [afprayogi/ai-internship-search-proto](https://github.com/afprayogi/ai-internship-search-proto) (`tools/offline_scraper.mjs`, commit `5bb942f`) — **dibaca kodenya saja, belum dites live**:
- **JobStreet**: `GET https://id.jobstreet.com/id/jobs?keywords=<q>&page=1` → JSON `window.SEEK_APOLLO_DATA` di HTML. Rawan Cloudflare (terdeteksi via header `cf-mitigated` / teks "Just a moment"); berhenti setelah 2 blokir. Deskripsi pencarian hanya teaser ±200 karakter, jadi script selalu ambil detail lengkapnya.
- **Glints**: `GET https://glints.com/id/opportunities/jobs/explore?keyword=<q>&country=ID` → JSON `__NEXT_DATA__`. **Halaman 1 saja** (halaman 2+ diambil client-side via GraphQL internal yang tidak di-reverse). 403/429 dihitung; berhenti setelah 2x.
- Keduanya best-effort: gagal/terblokir → 0 job dari sumber itu saja, LinkedIn tetap jalan. ID diberi prefix sumber (`jobstreet:123`, `glints:456`) supaya tidak bentrok dengan ID LinkedIn; kolom `sumber` mencatat asalnya.

### 6. Pencocokan CV — gratis, tanpa dependensi berat
File `cv_profile.json` (template contoh, `filled: false`) berisi skill, peran target, dan pengalamanmu. Cara pakai:
1. Isi `cv_profile.json` dengan skill + `target_roles` + `pengalaman_tahun` milikmu, lalu ubah `"filled"` menjadi `true`.
2. Tiap run, script menghitung **skor CV 0–100** (keyword/skill: 60% overlap skill, 25% peran target di judul, 15% kecocokan pengalaman) — hanya untuk 10 job teratas (`cvTopN`), tanpa torch/embeddings/API berbayar.
3. Skor CV tampil di laporan, pesan Telegram, dan kolom CSV 26.
4. **Bila `filled: false` atau skills kosong, pencocokan di-SKIP total** — run tetap jalan normal. Jangan isi file ini dengan data orang lain; file ini ter-commit di repo, jadi jangan taruh data pribadi sensitif (nama lengkap, nomor HP, alamat) di sini — cukup skill + peran + tahun pengalaman.

### 7. Heartbeat Telegram (hanya saat gagal) + mode `--seed`
- **Heartbeat**: Telegram dikirim HANYA bila run gagal — exception di tengah run, berhenti karena 429, atau 0 lowongan ditemukan padahal ada 429. Run sukses = diam (selain pesan per-job baru seperti biasa). Jadi kalau Telegram sepi padahal biasanya ada lowongan, itu sinyal sehat, bukan rusak.
- **`--seed`**: `python job_alert.py --seed` mengisi `seen_jobs.json` dari `job_id` yang sudah ada di `jobs_database.csv` — tanpa network sama sekali. Berguna setelah repo dibuat dari CSV lama, supaya run pertama tidak membanjiri Telegram dengan lowongan yang sebenarnya sudah tercatat. Opsi `--seed-from <file.csv>` untuk CSV lain.

### 8. Dashboard HTML statis
`generate_dashboard.py` (stdlib saja, tanpa network) membaca `jobs_database.csv` dan menulis `jobs_dashboard.html`: statistik (total, rata-rata skor, skor ≥80, per status/mode/sumber) + tabel semua lowongan diurutkan skor tertinggi. Workflow menjalankannya tiap run dan meng-commit hasilnya — buka langsung dari repo.
- **Untuk dibuka sebagai website**: aktifkan GitHub Pages di repo (Settings → Pages → Deploy from branch → `main`, folder `/ (root)`) — lalu dashboard bisa dibuka di `https://<username>.github.io/linkedin-job-alert/jobs_dashboard.html`. Itu langkah manual di GitHub, bukan dilakukan script.

## Format laporan per job baru

```
💼 Backend Developer — PT X
📍 Jakarta | Full-time | 2026-12-03
⭐ Skor HR: 82/100
✅ Skill cocok: Python, SQL, Git; Lokasi cocok: Jakarta
Kebutuhan:
• Pengalaman 2+ tahun Python / Go
• Familiar dengan PostgreSQL dan REST API
• ...
🔗 https://www.linkedin.com/jobs/view/xxxx
```

Di `jobs_report.md` formatnya sama tapi lebih lengkap, termasuk mode kerja, durasi, gaji, dan jumlah pelamar bila ada.

## File-file

- `job_alert.py` — script utama: cari (Guest API / JobSpy opsional / JobStreet & Glints opsional), funnel, dedupe, scoring + sub-skor, pencocokan CV, simpan CSV, kirim Telegram (opsional), heartbeat gagal, mode `--seed`
- `generate_dashboard.py` — dashboard HTML statis dari CSV (stdlib saja)
- `cv_profile.json` — template profil CV (contoh, `filled: false`); isi sendiri bila mau skor CV
- `jobs_dashboard.html` — dashboard hasil generate (dibuat otomatis tiap run workflow)
- `.github/workflows/job-alert.yml` — jadwal 4x sehari + commit balik hasil
- `config.json` — semua pencarian & kriteria screening
- `requirements.txt` — `requests`, `beautifulsoup4`, `python-jobspy`
- `seen_jobs.json` — daftar ID job yang sudah diproses (jangan dihapus, ini pencegah duplikat)
- `jobs_database.csv` — database spreadsheet (21 kolom, 13 baris awal)
- `jobs_report.md` / `jobs_new.json` — hasil run terakhir (dibuat otomatis; belum ada di paket awal)
- `SAMPLE_jobs_report.md` — contoh laporan dari test 2026-12-03
- `LICENSE` — MIT (JobSpy) + atribusi

## Troubleshooting

- `HTTP 429` di log → LinkedIn membatasi IP Actions. Tunggu jadwal berikutnya; bila berulang, turunkan frekuensi atau kurangi query. Jangan re-run manual berkali-kali.
- `JobSpy ... 429 (blocked: use a proxy)` → normal tanpa proxy; script otomatis fallback ke Guest API. Bila mau JobSpy tetap jalan, sediakan proxy.
- Job yang sama muncul lagi → `seen_jobs.json` terhapus atau workflow gagal push. Cek log step "Commit seen_jobs".
- Tidak ada Telegram masuk → cek `TELEGRAM_CHAT_ID` benar, kamu sudah `/start` ke bot, dan Secrets terisi. Tanpa Secrets pun workflow tetap jalan — cek `jobs_report.md` di repo.
- `USE_JOBSPY=1` tapi hasil 0 → cek log: bila ada "fallback ke Guest API", berarti JobSpy gagal dan Guest API yang bekerja. Bila Guest API juga 0, kemungkinan 429 — coba lagi di jadwal berikutnya.
- Telegram masuk "⚠️ Job alert GAGAL" → baca pesannya: itu heartbeat gagal (exception / stop-on-429 / 0 job + 429). Cek log Actions run tersebut; jadwal berikutnya tetap jalan otomatis.
- JobStreet/Glints 0 job padahal diaktifkan → cek log: "berhenti (2x terblokir)" berarti kena Cloudflare/403 — normal untuk sumber ini, LinkedIn tetap jalan. Nonaktifkan lagi di `extraSources` bila mengganggu.
- `python job_alert.py --seed` → tidak ada network, hanya mengisi `seen_jobs.json` dari CSV. Commit hasilnya bila dijalankan lokal.
