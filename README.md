# LinkedIn Job Alert — GitHub v2 (JobSpy MIT)

**Fase 1: Indonesia, Junior dulu. Luar negeri = plan lanjutan, belum aktif.**
**Versi GRATIS — tanpa Apify. Rp0/bulan. Jalan 4x sehari di GitHub Actions.**

```
GitHub Actions (gratis, 2.000 menit/bulan), 08.00 / 12.00 / 16.00 / 20.00 WIB
        ↓
Pencarian lowongan LinkedIn (lihat "Dua jalur pencarian" di bawah)
        ↓
Screening HR di job_alert.py (skor 0–100, min. 60)
        ↓
Database jobs_database.csv (21 kolom) + jobs_report.md di repo
        ↓ (opsional)
Telegram Bot (gratis) — hanya bila Secrets diisi
```

## Repo dasar & lisensi MIT

Repo ini memakai **[speedyapply/JobSpy](https://github.com/speedyapply/JobSpy)** sebagai repo dasar berlisensi MIT — library Python (`pip install python-jobspy`) yang mengambil lowongan dari LinkedIn, Indeed, ZipRecruiter, Glassdoor, SEEK, dan lain-lain. Lisensi aslinya (MIT, Copyright (c) 2023 Cullen Watson) disalin apa adanya di file [LICENSE](LICENSE), dan kode workflow/scoring/database di repo ini juga dirilis di bawah lisensi MIT yang sama.

Inspirasi tambahan (bukan dasar kode): [afprayogi/ai-internship-search-proto](https://github.com/afprayogi/ai-internship-search-proto) (MIT) — asisten pencarian magang Indonesia yang juga memakai endpoint guest LinkedIn tanpa login, lengkap dengan skor kecocokan.

## Dua jalur pencarian — baca ini dulu (jujur)

Ada dua jalur pencarian di `job_alert.py`. Yang dipakai tergantung environment variable `USE_JOBSPY`:

| Jalur | Cara | Status |
|---|---|---|
| **Guest API (default, `USE_JOBSPY` tidak diisi / `"0"`)** | Endpoint publik LinkedIn `jobs-guest/jobs/api/seeMoreJobPostings/search` + `jobPosting/<id>`, tanpa login | **Terbukti jalan.** 2026-12-03 15:44 WIB: HTTP 200, 10 job unik per halaman. 2026-12-04 ~02:02 WIB: 1 query + filter Easy Apply = 10 job unik (sempat 1x 429, pulih setelah retry 20 detik). |
| **JobSpy (opsional, `USE_JOBSPY=1`)** | `jobspy.scrape_jobs(site_name=["linkedin"], ...)` dari library MIT di atas | **Belum terbukti jalan tanpa proxy.** Test langsung 2026-12-04 02:15 WIB dari mesin lokal: 0 job, error `response status code 429 (blocked: use a proxy)`. Bila JobSpy kosong/gagal, script otomatis jatuh kembali ke Guest API — jadi mengaktifkan ini tidak pernah membuat hasil jadi 0. Di GitHub Actions (IP berbeda) JobSpy mungkin jalan; jangan mengklaim begitu sebelum mengetesnya di Actions. |

Kenapa Guest API jadi default padahal repo dasarnya JobSpy? Karena JobSpy sendiri di README-nya menulis: *"LinkedIn rate limits bursts of requests with a 429... Use proxies for larger searches."* Tanpa proxy, jalur itu kalah dari Guest API yang punya retry + jeda. JobSpy tetap ada di kode sebagai jalur alternatif yang sah (dan berguna bila suatu hari proxy tersedia), bukan sekadar nama di README.

## Peringatan jujur soal rate-limit 429

LinkedIn membatasi akses otomatis ke halaman publiknya. Gejala yang sudah benar-benar terjadi:

- 2026-12-03 siang: 7x HTTP 429 saat ambil detail berturut-turut (jeda 1 detik — terlalu cepat).
- 2026-12-03 ~16:22 WIB: run ulang timeout karena 429 beruntun dari IP mesin lokal.
- 2026-12-04 ~02:02 WIB: 1x 429, pulih setelah retry 20 detik.
- 2026-12-04 02:15 WIB: JobSpy LinkedIn 429, 0 job (tanpa proxy).

Yang sudah dilakukan script: retry 3x dengan jeda 20/40/60 detik untuk 429, jeda 2 detik antar query, jeda 3 detik antar detail. Kalau di GitHub Actions tetap sering 429: turunkan jadwal jadi 2x sehari, kurangi `searchQueries`, atau isi proxy untuk JobSpy (`proxies` di `scrape_jobs`). Jangan dipaksa jalan tiap 5 menit — itu cara tercepat kena blokir.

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
- `plan`: `"Fase 1 — Indonesia, Junior dulu. Luar negeri = plan lanjutan, belum aktif."`

### 4. Aktifkan + test

1. Tab Actions → pilih `LinkedIn Job Alert` → Run workflow (tombol manual).
2. Cek log: harus ada baris `Total unik dari pencarian: ... job`.
3. Cek file `jobs_report.md` dan `jobs_database.csv` yang ter-commit otomatis.
4. Jadwal otomatis: 08.00, 12.00, 16.00, 20.00 WIB (cron UTC `0 1,5,9,13 * * *`).

## Skema database — `jobs_database.csv` (21 kolom)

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

Isi awal: 13 lowongan dari test 2026-12-03 15:44 WIB (2 query pertama). Untuk 13 baris lama ini, `deskripsi_lengkap` hanya berisi ringkasan + catatan — deskripsi utuh tidak tersimpan dari test awal; job baru menyimpan deskripsi lengkap.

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

- `job_alert.py` — script utama: cari (Guest API / JobSpy opsional), dedupe, scoring, simpan CSV, kirim Telegram (opsional)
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
