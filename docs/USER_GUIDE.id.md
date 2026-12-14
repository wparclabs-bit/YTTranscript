# Panduan Pengguna YTTranscript

[English](USER_GUIDE.md) | **Bahasa Indonesia (Aktif)**

**Berlaku untuk YTTranscript v1.14.0 · Windows 10 (1809+) / Windows 11, 64-bit**

YTTranscript adalah studio portabel untuk Windows yang menggabungkan transkrip
YouTube, ringkasan AI, perekaman rapat, dan ekspor dokumen. Unduh subtitle dari
YouTube, rekam rapat langsung dari mikrofon dan speaker, transkripsikan audio
secara offline dengan Whisper, ubah transkrip apa pun menjadi ringkasan AI atau
diagram editorial, lalu ekspor hasilnya sebagai PDF, HTML, Markdown, Obsidian,
atau Notion.

Semua hal tersimpan di satu folder di samping `YTTranscript.exe` - pengaturan,
kunci, rekaman, dan hasil kerja - sehingga Anda bisa menyalinnya ke flashdisk dan
melanjutkan pekerjaan di PC lain. Tidak ada yang ditulis ke AppData atau registry
Windows.

Panduan ini mengikuti antarmuka v1.14.0 yang benar-benar dirilis, satu alur kerja
per bab. Semua tangkapan layar berasal dari mode demo offline, jadi tidak memuat
API key, path pribadi, atau dokumen asli.

![Antarmuka YTTranscript dalam Bahasa Indonesia](screenshots/03-new-batch-bahasa-indonesia.png)

*Antarmuka bisa sepenuhnya berbahasa Indonesia - ganti kapan saja dari Rail atau
Settings → Engine & Appearance.*

> **Tips:** sebelum menjalankan aplikasi pertama kali, Anda hanya perlu membaca
> bab 1-2. Bab lainnya berdiri sendiri dan bisa dibuka sesuai kebutuhan.

**Daftar Isi**

1. [Instalasi, Peluncuran Pertama dan Folder Portabel](#1-instalasi-peluncuran-pertama-dan-folder-portabel)
2. [Menyiapkan Penyedia AI](#2-menyiapkan-penyedia-ai)
3. [Transkripsi: Cloud STT atau Whisper Lokal](#3-transkripsi-cloud-stt-atau-whisper-lokal)
4. [Mengunduh Transkrip YouTube](#4-mengunduh-transkrip-youtube)
5. [Watchlist: Channel dan Playlist](#5-watchlist-channel-dan-playlist)
6. [Merekam Rapat Secara Langsung](#6-merekam-rapat-secara-langsung)
7. [Mengimpor Audio dan Video Rapat](#7-mengimpor-audio-dan-video-rapat)
8. [Meringkas Transkrip yang Sudah Ada](#8-meringkas-transkrip-yang-sudah-ada)
9. [Document Studio, Diagram dan Token Usage](#9-document-studio-diagram-dan-token-usage)
10. [Meta-Summary Lintas Sumber](#10-meta-summary-lintas-sumber)
11. [Mengekspor Dokumen](#11-mengekspor-dokumen)
12. [Tampilan, UI Bilingual dan Perawatan](#12-tampilan-ui-bilingual-dan-perawatan)
13. [Keyboard, Keamanan dan Privasi](#13-keyboard-keamanan-dan-privasi)
14. [Troubleshooting dan FAQ](#14-troubleshooting-dan-faq)

---

## 1. Instalasi, Peluncuran Pertama dan Folder Portabel

### 1.1 Ekstrak dan jalankan

1. Unduh `YTTranscript-v1.14.0-Portable-win64.zip` dari
   [halaman GitHub Releases](https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.14.0).
2. Ekstrak ZIP ke folder biasa atau flashdisk. Pertahankan semua file hasil
   ekstrak dalam satu folder - jangan jalankan executable dari dalam folder build.
3. Klik dua kali `YTTranscript.exe`. Pada peluncuran pertama, aplikasi membuat
   pengaturan dan folder kerja dari nilai default yang aman.
4. Windows SmartScreen mungkin memberi peringatan karena executable belum
   ditandatangani: pilih **More info → Run anyway**.
5. Di Windows 10, pasang runtime Microsoft Edge WebView2 sekali jika diminta.
   Windows 11 sudah menyertakannya.

Tidak perlu installer, hak administrator, Node.js, akun online, atau layanan
cloud untuk membuka aplikasi.

### 1.2 Folder portabel

```text
YTTranscript/
├── YTTranscript.exe          # satu-satunya executable yang Anda buka
├── _internal/                # runtime dan berkas antarmuka bawaan
├── bin/
│   ├── yt-dlp.exe            # mesin unduh video (bisa diperbarui di Settings)
│   └── ffmpeg.exe            # OPSIONAL, dipasang saat dibutuhkan
├── assets/fonts/             # font bawaan
├── data/                     # pengaturan, kunci, rekaman, dan model Anda
├── Output/                   # transkrip, ringkasan, PDF, diagram, aset
└── README.md
```

`data/` adalah profil aplikasi Anda: pengaturan, prompt tersimpan, arsip
unduhan, vault kunci terenkripsi, profil browser, rekaman, model Whisper, dan
watchlist. Memindahkan folder ini mempertahankan pengaturan Anda. Jika dipindah
ke PC lain, semuanya tetap ada kecuali kunci terenkripsi, yang perlu ditempel
ulang di mesin tersebut.

`Output/` disusun per channel atau per rapat:

```text
Output/<Channel>/
├── Transcript/YYYY-MM-DD - Judul Video.md
├── Summary/YYYY-MM-DD - Judul Video [Exhaustive].md
├── Summary/YYYY-MM-DD - Judul Video [Exhaustive].pdf
└── assets/<video_id>.jpg
```

Rapat dan media impor memakai bentuk yang sama di bawah
`Output/_Meetings/<tanggal_Judul>/` dan `Output/_LocalMedia/<Judul>/`.
Meta-summary disimpan terpisah di `Output/_MetaSummaries/`.

### 1.3 Dua tema, dua bahasa

![New Batch dengan tema Mauve Dark](screenshots/01-new-batch-dark.png)

![Workspace yang sama dalam mode Light](screenshots/02-new-batch-light.png)

Rail di sebelah kiri adalah navigasi utama: New Batch, Live Pipeline, Document
Studio, Manual Summarize, Watchlist, dan Meetings & Media. Tombol tema, pengalih
bahasa EN/ID dan tombol **Panduan Pengguna** ada di Rail; Settings dibuka dari
ikon gear di bagian bawahnya. Kedua pilihan langsung berlaku dan diingat di folder
portabel Anda. Lihat bab 12 untuk detailnya.

> **Tips:** bahasa antarmuka (EN/ID) hanya mengubah menu dan label. Bahasa
> transkrip atau ringkasan yang Anda hasilkan tidak ikut berubah.

---

## 2. Menyiapkan Penyedia AI

Buka **Rail → Settings (gear) → AI Provider**. Ringkasan AI, ringkasan manual,
dan meta-summary membutuhkan satu profil penyedia yang berfungsi. Unduhan,
perekaman, dan Whisper lokal tidak membutuhkannya.

![Settings → profil AI](screenshots/11-settings-ai-profiles.png)

### 2.1 Membuat profil

1. Pilih template cepat: **OpenAI**, **NVIDIA NIM**, **Anthropic Claude**,
   **Google Gemini**, **OpenRouter**, **Ollama (Local)**, atau profil kustom yang
   kompatibel OpenAI.
2. Isi **API Base URL** (lihat tabel di bawah).
3. Tempel **API Key** satu kali. Kunci bersifat write-only: aplikasi
   mengenkripsinya dengan Windows DPAPI dan hanya menampilkan status seperti
   `Configured · sk-p••••`. Tidak ada tombol Show/Hide, dan itu memang disengaja.
4. Klik **Fetch Models**, pilih model, lalu opsional pin di **Saved & Recent
   Models**.
5. Klik **Test Connection** untuk memverifikasi URL, kunci, dan model sekaligus.
6. Aktifkan profil. Profil dan model aktif juga muncul di pengalih AI pada New
   Batch dan Manual Summarize.

| Penyedia | Contoh API Base URL |
|---|---|
| OpenAI | `https://api.openai.com/v1` |
| NVIDIA NIM | `https://integrate.api.nvidia.com/v1` |
| OpenRouter | `https://openrouter.ai/api/v1` |
| Anthropic | `https://api.anthropic.com/v1` |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta` |
| Ollama (lokal) | `http://localhost:11434/v1` |
| LM Studio (lokal) | `http://localhost:1234/v1` |

### 2.2 Bekerja dengan beberapa profil

Profil saling independen. Anda bisa menyimpan profil cloud untuk ringkasan berat,
profil Ollama lokal untuk kerja offline, dan profil cloud kedua untuk vendor
lain. Mengganti profil aktif hanya mengubah kredensial dan model yang dipakai
panggilan AI berikutnya. Model tersimpan dan terakhir dipakai hanyalah pintasan,
bukan kredensial.

### 2.3 Aturan vault yang perlu diketahui

- Kunci tidak pernah muncul di berkas pengaturan, log, status pekerjaan, atau ZIP
  distribusi.
- Kunci terenkripsi terikat pada pengguna Windows dan PC yang menyimpannya. Di PC
  lain statusnya menjadi **Locked to another PC**: tempel ulang kuncinya dan
  semua pengaturan lain tetap berfungsi.
- Server lokal (Ollama, LM Studio) menerima kunci kosong.
- **Chunk Char Limit** menentukan kapan transkrip panjang dipecah menjadi
  beberapa bagian (rentang 8.000-120.000 karakter).
- `[x] Also export PDF` aktif secara default untuk pekerjaan ringkasan.

> **Catatan:** model kosong pada template baru memang disengaja. Simpan kunci,
> klik **Fetch Models**, lalu pilih model sebelum ringkasan pertama.

---

## 3. Transkripsi: Cloud STT atau Whisper Lokal

Buka **Settings → Transcription & Archive** untuk mengatur speech-to-text. Fitur
ini dipakai oleh rapat, media impor, sesi Live Recorder, dan video YouTube tanpa
subtitle.

![Settings → Transcription](screenshots/12-settings-transcription.png)

### 3.1 Cloud STT

Empat penyedia didukung: **Gemini**, **Speechmatics**, **Deepgram**, dan
**AssemblyAI**. Untuk setiap penyedia:

1. Pilih penyedia dan model.
2. Tempel kuncinya satu kali lalu klik **Save Key**. Kunci disimpan terenkripsi
   dan bersifat write-only, dengan petunjuk 4 karakter dan status (configured,
   missing, locked to another PC, atau reusing the AI profile).
3. Pilih mode bahasa (campuran Indonesia-Inggris, Indonesia, Inggris, atau
   deteksi otomatis), region bila relevan, ukuran chunk, dan diarisasi pembicara.
4. Klik **Test Connection**.
5. Opsional aktifkan **Auto-transcribe YouTube videos without captions**.

Gemini bisa memakai ulang kunci profil AI yang aktif. Audio baru meninggalkan
komputer Anda saat Anda sendiri memulai pekerjaan transkripsi. Audio sementara
dan checkpoint dihapus setelah proses selesai.

### 3.2 Whisper Lokal (offline, tanpa kunci)

Pilih **Local (whisper.cpp)** sebagai penyedia. Tidak ada API key yang dipakai dan
audio tidak pernah meninggalkan PC Anda.

![Settings → Transcription dengan Local Whisper](screenshots/13-settings-whisper-local.png)

1. **Runtime:** pasang **OpenBLAS CPU** (disarankan untuk CPU), **Standard CPU**,
   **NVIDIA CUDA 12.4**, atau **CUDA 11.8**. Unduhan diverifikasi dan dipasang
   secara atomik; jika CUDA gagal, aplikasi mencoba ulang di CPU.
2. **Model:** unduh satu model ke folder portabel Anda: `tiny`, `base`, `small`
   (default), `large-v3-turbo-q5_0`, atau `medium`. Unduhan bisa dibatalkan dan
   diverifikasi; penghapusan memerlukan dua langkah.
3. **FFmpeg:** pasang `ffmpeg.exe` dari **Settings → Engine & Appearance** jika
   checklist kesiapan memintanya. Whisper membutuhkan input mono 16 kHz.
4. Pastikan checklist **Runtime / Model / FFmpeg** berwarna hijau sebelum mulai.

Whisper lokal tidak memberi label pembicara. Rekaman panjang dipecah menjadi
beberapa bagian dan dilanjutkan dari checkpoint.

### 3.3 Pilih transkripsi yang mana?

| Situasi | Pilihan yang disarankan |
|---|---|
| Transkrip cepat dan akurat dengan label pembicara | Cloud STT dengan diarisasi |
| Kerja offline, tanpa API key, audio privat | Whisper Lokal |
| Rapat sangat panjang di PC lambat | Cloud STT, atau Whisper Lokal dengan model kecil |
| Percakapan campuran Indonesia-Inggris | Cloud STT dengan mode bahasa Indo-English |
| Hanya butuh transkrip kasar dari rekaman bersih | Whisper Lokal `small` |

---

## 4. Mengunduh Transkrip YouTube

Buka **Rail → New Batch**.

1. Tempel URL video, Shorts, playlist, atau channel YouTube, atau muat berkas
   `.txt`.
2. Periksa jumlah yang terdeteksi (maksimal 10 video baru per proses).
3. Tentukan apakah ingin **Auto-Summarize** selama jeda antar video, pilih preset,
   dan putuskan apakah PDF ikut diekspor.
4. Klik **Start Batch**. **Pause / Resume** dan **Cancel** tetap tersedia di
   tampilan dan di Rail.

Yang dijamin oleh antrean:

- Video diproses **satu per satu**, tidak pernah paralel.
- Ada jeda acak **45-75 detik** antar video; video terakhir tidak diberi jeda.
- Permintaan diberi jarak agar YouTube tidak membatasi terlalu cepat.
- Subtitle diunduh dalam bahasa aslinya: subtitle manual lebih dulu, lalu
  subtitle otomatis asli.
- Video yang sudah pernah diunduh dilewati lewat arsip.
- Jika YouTube membalas HTTP 429, antrean berhenti dan memberi tahu Anda - tidak
  ada percobaan ulang beruntun.
- Ringkasan atau PDF yang gagal dicatat sebagai peringatan dan tidak
  menghentikan unduhan.
- Hanya satu pekerjaan (unduh, ringkas, PDF, transkripsi, sinkronisasi, atau
  pembaruan) yang berjalan pada satu waktu.

![Live Pipeline dengan log dan pill token usage](screenshots/04-live-pipeline-token-usage.png)

**Live Pipeline** menampilkan tahapan, penghitung, dan log teknis yang bisa
dilipat. Saat pekerjaan selesai, banner penyelesaian menawarkan **Open Result
Folder** dan, untuk pekerjaan AI, pill token usage (bab 9). Setiap transkrip
disimpan sebagai Markdown dengan judul bab, timestamp yang bisa diklik, dan
bagian verbatim.

> **Tips:** saat terjadi 429, berhentilah sementara dan coba lagi nanti. Batas
> 10 video dan jeda default adalah perlindungan terbaik untuk IP Anda.

---

## 5. Watchlist: Channel dan Playlist

Buka **Rail → Watchlist**. Sumber disimpan di folder portabel Anda dan
pengecekan hanya membaca metadata.

![Watchlist dengan sumber yang dipantau](screenshots/09-watchlist.png)

1. Tambahkan URL playlist atau channel dan beri label.
2. Klik **Check All** (atau cek satu sumber) untuk mengambil unggahan terbaru.
   Cookies yang diatur di Settings dipakai untuk sumber privat atau unlisted.
3. Video baru muncul di bawah sumbernya dengan badge jumlah belum dilihat di
   Rail.
4. Pilih video yang Anda inginkan, atau abaikan yang tidak perlu.
5. Unduh pilihan tersebut - prosesnya memakai pipeline batch biasa, melewati
   video yang sudah diarsip, dan menghormati batas per batch. Video yang tidak
   dipilih tetap terdaftar.

Jika terjadi 429 saat pengecekan, sinkronisasi itu berhenti alih-alih mencoba
terus-menerus. Pengecekan watchlist juga mengikuti aturan satu pekerjaan dalam
satu waktu.

---

## 6. Merekam Rapat Secara Langsung

Buka **Rail → Meetings & Media → Live Recorder**.

![Live Recorder dengan kontrol rekaman](screenshots/07-live-recorder.png)

### 6.1 Persiapan rekaman

1. Pilih **Dual Track**, **Mic Only**, atau **System Audio Only**.
2. Pilih mikrofon WASAPI dan/atau pasangan loopback dari output default.
3. Opsional jalankan **Test Audio** selama 10 detik dan perhatikan level meter.

Tidak ada stream yang terbuka saat idle. Tidak ada yang diunggah selama merekam.

### 6.2 Rekam, jeda, pulihkan

- **Record** memulai sesi. Timer, jumlah segmen, dan dua level meter diperbarui
  langsung, dan pill di bilah atas menandai **REC** atau **PAUSED** di setiap
  halaman.
- **Pause** melepas stream perangkat; **Resume** membukanya kembali.
- **Stop** hanya menyelesaikan berkas. Transkripsi selalu langkah berikutnya yang
  terpisah dan eksplisit.
- Rekaman ditulis sebagai segmen 60 detik yang tahan crash. Jika aplikasi atau PC
  mati, banner pemulihan menawarkan **Recover** atau **Discard** pada peluncuran
  berikutnya.
- Rekaman tetap di `data/recordings/` sampai Anda mentranskripsikan atau
  menghapusnya.

### 6.3 Mentranskripsikan sesi

Pilih sesi yang sudah selesai, isi judul, peserta, nama pembicara lokal, dan
preset, lalu klik **Transcribe & Generate MoM**. Mikrofon Anda diberi label
`You` dan audio sistem `Remote` / `Remote 1..N`. Hasilnya masuk ke
`Output/_Meetings/`.

**Delete local recording after successful transcription** bersifat opt-in, mati
secara default, dan tidak pernah dijalankan setelah pekerjaan yang sebagian atau
dibatalkan.

> **Tips:** pakai **Dual Track** untuk rapat online - suara Anda dan peserta lain
> terekam - dan **Mic Only** untuk percakapan tatap muka.

---

## 7. Mengimpor Audio dan Video Rapat

Buka **Rail → Meetings & Media → Import Media**.

![Import Media untuk berkas rapat dan media lokal](screenshots/08-import-media.png)

1. Pilih **Meeting (MoM)** atau **Local Media**.
2. Klik **Choose Audio / Video File**. Format yang didukung: `.mp4`, `.mkv`,
   `.webm`, `.mov`, `.m4a`, `.mp3`, `.wav`, `.ogg`, `.opus`, `.flac`.
3. Isi judul (terisi otomatis), peserta opsional, dan preset ringkasan (Minutes of
   Meeting adalah default untuk rapat).
4. Opsional aktifkan **Auto-Summarize**.
5. Periksa strip pra-terbang: penyedia STT aktif, status kunci, dan status mesin audio,
   lengkap dengan pintasan ke Settings.
6. Klik **Transcribe & Summarize** atau **Transcribe Only**.

Aplikasi mengekstrak audio, mentranskripsikan per bagian, menulis transkrip, lalu
meringkas dan mengekspor. Karena transkrip ditulis lebih dulu, ringkasan yang
gagal tidak akan menghilangkan transkrip - Anda bisa meringkas ulang nanti di
Document Studio. Berkas panjang dipecah dengan offset yang tepat, dan label
pembicara bergantung pada penyedia yang dipilih. `ffmpeg.exe` dipasang saat
dibutuhkan dan tidak pernah ikut dalam ZIP.

---

## 8. Meringkas Transkrip yang Sudah Ada

Buka **Rail → Manual Summarize** untuk meringkas transkrip yang sudah Anda
miliki, termasuk berkas Markdown lama dari channel atau folder mana pun.

![Manual Summarize](screenshots/10-manual-summarize.png)

1. Klik **Select File(s)** atau **Select Folder**; jumlah yang ditemukan muncul.
2. Pilih preset:

   | Preset | Tag berkas | Paling cocok untuk |
   |---|---|---|
   | Exhaustive Analyst | `[Exhaustive]` | Ringkasan eksekutif, uraian mendalam dengan timestamp, data poin, dan checklist. |
   | Executive Brief | `[Brief]` | Tesis inti, 3-5 pilar, implikasi, dan 3 aksi utama. |
   | Deep Study Notes | `[Study Notes]` | Konsep, mental model, contoh, glosarium, dan concept map opsional. |
   | Actionable SOP | `[SOP]` | Prasyarat, alat, langkah bertimestamp, dan checklist verifikasi. |
   | Minutes of Meeting | `[MoM]` | Keputusan, tabel aksi dengan PIC dan tenggat, serta pertanyaan terbuka. |
   | Editorial Flowchart | `[Flowchart]` | Satu atau dua diagram vektor yang tervalidasi. |
   | Custom Prompt | `[Custom]` | Template Anda sendiri yang bisa diedit. |

3. Opsional edit system prompt. Perubahan yang belum disimpan tetap dipakai untuk
   proses ini; **Save Prompt** menyimpannya, **Reset Default** mengembalikan teks
   bawaan.
4. Tentukan **Overwrite existing** (mati secara default: ringkasan dengan tag yang
   sama dilewati tanpa panggilan API) dan klik **Generate Summary**.

Transkrip yang sangat panjang dipecah dan diringkas bertahap secara otomatis,
dengan mempertahankan timestamp dan angka yang tepat. Bahasa keluaran mengikuti
aturan tetap: transkrip Indonesia diringkas dalam Bahasa Indonesia, bahasa lain
dalam Bahasa Inggris. Teks tidak pernah diterjemahkan.

![Settings → Prompt Presets](screenshots/14-settings-presets.png)

Settings → Prompt Presets adalah editor untuk tujuh preset bawaan yang sama,
dengan badge **Customized**, Save, Reset Default, dan Reset All. Reset All hanya
memulihkan preset bawaan; preset kustom hasil impor tetap disimpan.

**Preset Pack (ekspor/impor JSON):** gunakan **Export Pack** untuk menyimpan semua
preset ke file `.json` dan **Import Pack** untuk membawa preset dari instalasi lain.
Pack divalidasi skemanya sebelum diterapkan (versi, jumlah entri, batas panjang per
field dan batas 512 KB); pack tidak menimpa preset bawaan yang belum dimodifikasi
kecuali ditandai sebagai customized. Preset hasil impor muncul di daftar yang sama
dengan badge **Custom** dan bisa diedit seperti preset lain. Pilih preset kustom
lalu klik **Delete** dua kali (tombol meminta konfirmasi) untuk menghapusnya; preset
bawaan tidak bisa dihapus. Jika preset yang dihapus sedang aktif, aplikasi kembali
ke Exhaustive Analyst.

---

## 9. Document Studio, Diagram dan Token Usage

Buka **Rail → Document Studio**, atau klik hasil di banner penyelesaian.

![Document Studio dengan diagram editorial dan token usage](screenshots/05-document-studio-diagram.png)

- **Tab Summary / Transcript** berpindah antara ringkasan dan teks sumber.
- **Pengalih preset** mengubah ringkasan tersimpan yang ditampilkan.
- **Re-summarize** menjalankan ulang preset terpilih, dengan opsi menimpa dan
  mengekspor PDF.
- **Export / Open / Re-export PDF**, **Copy Markdown**, dan **Show in Folder**
  bekerja pada dokumen saat ini.
- **Rename / Delete** dijaga ketat: judul divalidasi, penghapusan butuh konfirmasi
  dua langkah, dan pilihan dialihkan dengan aman setelahnya.
- Ringkasan flowchart menambahkan penampil diagram inline plus **Export SVG**,
  **Export HTML**, dan **Copy JSON**.

### 9.1 Diagram editorial

Diagram Mermaid dirender oleh mesin deterministik bawaan dengan 18 kemampuan
diagram (alur, hierarki, struktur, interaksi, skema, dan grafik kuantitatif).
Hasilnya adalah seni vektor bersih dengan teks yang bisa dipilih dan palet aksen
yang terkendali. Tipe diagram yang tidak didukung jatuh ke penampil Mermaid
bawaan atau blok kode bergaya. Render yang sama dipakai di Studio, ekspor HTML
Reader, dan PDF.

### 9.2 Token usage

Setiap ringkasan AI dan meta-summary mencatat pemakaian yang benar-benar
dilaporkan penyedia: provider, model, token masukan, token keluaran, total token,
dan jumlah panggilan. Tidak ada yang diperkirakan.

Pill monospace netral muncul di tiga tempat:

- baris metadata **Document Studio**,
- **banner penyelesaian pekerjaan**, dan
- header **Live Pipeline** saat selesai.

Pill menampilkan total; tooltip-nya memuat provider, model, token masukan dan
keluaran, serta jumlah panggilan. Dokumen lama tanpa data pemakaian tidak
menampilkan pill sama sekali. Tanda `*` berarti total bersifat sebagian karena
ada panggilan yang tidak melaporkan pemakaian.

---

## 10. Meta-Summary Lintas Sumber

Pilih **2-10 item library yang memenuhi syarat** di Rail (transkrip atau
ringkasan YouTube, rapat, media lokal). Meta-summary sendiri adalah keluaran dan
tidak pernah menjadi masukan. Rail yang terbuka selalu menampilkan entri
Meta-Summary dan menjelaskan minimum 2 sumber; Rail yang terlipat menampilkan
satu ikon ringkas yang membuka Rail dan masuk ke mode pemilihan. Klik
**Synthesize** saat siap.

![Modal Meta-Summary dengan dua sumber dan preflight](screenshots/06-meta-summary-modal.png)

1. **Pilih mode sintesis:** Master Guide, Comparison Matrix, Actionable Playbook /
   SOP, Consensus vs. Debate, atau Study / Q&A Pack. Masing-masing punya cetak
   biru bagian dalam Bahasa Inggris dan Bahasa Indonesia.
2. **Baca preflight inspector.** Setiap sumber diukur (kata, karakter, perkiraan
   token, bahasa terdeteksi) dan ditandai jika kosong atau terlalu pendek, musik
   atau lirik, kemungkinan duplikat, atau hanya ringkasan. Hapus centang sumber
   yang ditandai dengan satu klik, atau pakai **Uncheck flagged**. Pill
   sources · tokens · strategy diperbarui langsung.
3. Opsional isi topik fokus, bahasa keluaran, instruksi lanjutan, dan judul.
4. Klik **Generate**. Aplikasi memilih Direct atau 2-Pass Map-Reduce sesuai ukuran.

Pengaman: sumber yang keluar topik atau musik dipindahkan ke bagian **Skipped &
Outlier Sources**, duplikat menggabungkan sitasinya, hanya sitasi `[S1]..[SN]`
yang bertahan, URL karangan ditolak, dan Source Index deterministik ditambahkan
dari metadata asli. Hasilnya ditulis ke `Output/_MetaSummaries/` dan dibuka di
Document Studio dengan provenance mode, strategi, dan sumber.

### 10.1 Ringkasan biasa atau meta-summary?

| Anda ingin... | Pakai |
|---|---|
| Meringkas satu video, rapat, atau berkas | Ringkasan biasa (New Batch, Import Media, atau Manual Summarize) |
| Menggabungkan catatan beberapa video menjadi satu panduan | Meta-Summary → Master Guide |
| Membandingkan beberapa sumber poin demi poin | Meta-Summary → Comparison Matrix |
| Menemukan titik sepakat dan tidak sepakat | Meta-Summary → Consensus vs. Debate |
| Menjadikan seri kursus sebagai materi belajar | Meta-Summary → Study / Q&A Pack |
| Menyusun prosedur yang bisa diulang dari banyak dokumen | Meta-Summary → Actionable Playbook / SOP |

---

## 11. Mengekspor Dokumen

Setiap ekspor dimulai dari dokumen atau batch yang menghasilkannya. Tujuan ekspor
diatur di **Settings → Exports**.

![Settings → Exports](screenshots/16-settings-exports.png)

| Ekspor | Dari mana | Yang Anda dapatkan |
|---|---|---|
| PDF | Document Studio, atau batch `[x] Also export PDF` | PDF vektor dengan teks yang bisa dipilih dan diagram editorial inline - tanpa browser. |
| HTML Reader | Document Studio → Export | Satu berkas `.html` offline mandiri dengan CSS/JS inline, diagram terang/gelap, daftar isi, tombol salin, dan stylesheet cetak. |
| Bundle | Document Studio → Export | Satu folder berisi Markdown, HTML Reader, dan PDF sekaligus. |
| Obsidian | Document Studio atau Settings → Exports | `.md` siap vault dengan YAML frontmatter, aset yang disalin, dan tautan gambar yang diperbarui di vault/subfolder Anda. |
| Notion | Document Studio atau Settings → Exports | Halaman Notion yang dibuat lewat REST API; token integrasi tetap terenkripsi di vault. |

Obsidian dan Notion bisa mengekspor otomatis setelah ringkasan berhasil jika opsi
itu diaktifkan. Ekspor yang gagal dilaporkan sebagai peringatan dan tidak pernah
merusak Markdown sumber. Kegagalan PDF tidak mengubah ringkasan `.md`.

---

## 12. Tampilan, UI Bilingual dan Perawatan

### 12.1 Bahasa dan tema

- Ganti bahasa dari pengalih di Rail atau **Settings → Engine & Appearance →
  Interface language**. Nilai yang tidak dikenal jatuh ke Bahasa Inggris,
  pilihannya diingat di pengaturan portabel, dan langsung berlaku tanpa restart.
- Bahasa antarmuka **bukan** bahasa konten: preset tag, system prompt, dan bahasa
  keluaran transkrip/ringkasan tidak ikut berubah.
- Tombol tema mengganti antara **Mauve Dark + aksen Tomato** dan tema Light yang
  hangat dari Rail atau Settings. Keduanya memenuhi kontras WCAG AA, dan diagram
  dirender ulang dengan warna yang sesuai tema.

### 12.2 Perawatan

![Settings → Engine & Appearance](screenshots/15-settings-engine-appearance.png)

- **yt-dlp updater:** memeriksa versi, memverifikasi biner baru dengan SHA-256, dan
  menggantinya secara atomik. Tidak bisa berjalan saat ada pekerjaan lain.
- **App update checker:** memeriksa GitHub Releases dan menampilkan catatan rilis,
  tetapi tidak pernah mengunduh atau memasang otomatis. Pill yang bisa ditutup
  muncul jika ada pembaruan.
- **Audio Engine (ffmpeg):** memasang build statis resmi saat dibutuhkan.
- **Archive:** melihat atau menghapus arsip unduhan (penghapusan dua langkah) agar
  video lama bisa diunduh lagi.
- **Output folder:** membuka folder hasil dari Rail atau banner penyelesaian.
- **Panduan Pengguna:** ikon buku di footer Rail (atau **Open User Guide** di
  Settings → Engine & Appearance) membuka panduan HTML offline sesuai bahasa
  antarmuka Anda (EN atau ID) di browser default. File-nya ada di folder
  `UserGuide` di samping executable; tidak ada yang diunduh.

---

## 13. Keyboard, Keamanan dan Privasi

### 13.1 Navigasi keyboard

![Rail terlipat di Document Studio](screenshots/17-library-collapsed-rail.png)

- **Tab / Shift+Tab** berpindah antar kontrol; modal menjebak fokus dan
  mengembalikannya saat ditutup. **Enter / Space** mengaktifkan tombol, checkbox,
  dan toggle.
- Dropdown mendukung tombol panah, Home/End, Enter untuk memilih, dan Escape
  untuk menutup.
- Rail adalah daftar navigasi fokus biasa; lipat/buka ada pada tombol panel di
  atasnya.
- Modal Settings menggeser panel kanannya sehingga semua kontrol bisa dijangkau
  pada ukuran jendela minimum.

Tidak ada pintasan global satu tombol yang bisa memicu pekerjaan; aksi destruktif
selalu memerlukan aktivasi fokus yang eksplisit.

### 13.2 Jaminan keamanan dan privasi

- **Penyimpanan portabel:** tidak ada yang ditulis ke AppData, ProgramData, atau
  registry. Pengaturan, prompt, arsip, profil browser, log, dan hasil ada di
  samping executable.
- **Keamanan rahasia:** kunci AI, kunci speech-to-text, dan token Notion hanya ada
  di vault terenkripsi. Di antarmuka semuanya write-only dan dibersihkan dari log,
  pesan error, serta status pekerjaan.
- **Akses jaringan eksplisit:** fetch YouTube dan panggilan AI/STT hanya terjadi
  saat Anda memulai aksi tersebut. Whisper lokal, perekaman, dan semua render
  Studio/PDF/HTML berjalan offline.
- **Audio sementara:** audio sementara dan checkpoint dihapus setelah proses
  selesai; proses sebagian menyimpannya hanya untuk melanjutkan. Keduanya tidak
  pernah ikut distribusi.
- **Satu pekerjaan dalam satu waktu:** kunci bersama mencegah pekerjaan jaringan
  atau disk yang tumpang tindih. Pembatalan global tidak pernah menghentikan
  rekaman langsung.
- **Higiene rilis:** ZIP tidak memuat pengaturan, prompt, kunci, profil browser,
  atau hasil generate.

> **Privasi:** rekaman dan dokumen Anda tetap lokal kecuali Anda sendiri memulai
> permintaan transkripsi cloud atau AI.

---

## 14. Troubleshooting dan FAQ

### Aplikasi tidak mau terbuka

- Pastikan WebView2 terpasang (Windows 10).
- Ekstrak ZIP secara lengkap; jangan jalankan dari folder build.
- Coba **More info → Run anyway** di SmartScreen.
- Periksa `error.log` di samping `YTTranscript.exe` untuk baris error yang sudah
  dibersihkan.

### API key saya tertulis "Locked to another PC"

Kunci terenkripsi terikat pada pengguna Windows dan PC. Tempel ulang kunci di
mesin ini. Profil, model, prompt, dan hasil tidak terpengaruh.

### Ringkasan AI gagal

- Buka Settings → AI Provider dan klik **Test Connection**.
- Periksa base URL, protokol, model, dan kunci.
- Gunakan **Fetch Models** untuk memastikan model tersedia di penyedia tersebut.
- Server lokal (Ollama/LM Studio) harus berjalan dan biasanya tidak butuh kunci.

### Unduhan YouTube macet atau berhenti

- HTTP 429 adalah perilaku yang diharapkan: antrean berhenti untuk melindungi IP
  Anda. Tunggu dan coba lagi nanti.
- Biarkan rentang jeda dan batas 10 video pada nilai default.
- Perbarui `yt-dlp.exe` dari Settings → Engine jika URL berhenti terbaca.
- Playlist diproses berurutan; playlist besar memang butuh waktu.

### Ada video yang dilewati

Mungkin video itu sudah ada di arsip unduhan. Hapus entri arsipnya (dua langkah)
jika Anda benar-benar ingin mengunduhnya lagi.

### Video tidak punya subtitle

Aktifkan **Auto-transcribe YouTube videos without captions** di Settings →
Transcription, siapkan kunci cloud STT atau Local Whisper, dan pastikan
`ffmpeg.exe` terpasang untuk ekstraksi audio.

### Rapat atau media lokal gagal

- Periksa strip pra-terbang: penyedia STT, status kunci, dan mesin audio.
- Pasang `ffmpeg.exe` dari Settings → Engine.
- Untuk Local Whisper, periksa checklist Runtime / Model / FFmpeg.
- Berkas sangat panjang dipecah; proses sebagian dilanjutkan dari checkpoint.

### Rekaman tidak ada suaranya

- Pilih perangkat WASAPI yang benar dan jalankan **Test Audio**.
- Untuk audio sistem pilih pasangan loopback dari output default.
- Periksa volume Windows dan level meter aplikasi sebelum merekam.

### Rekaman terputus

Gunakan banner pemulihan saat aplikasi dibuka lagi: **Recover** mempertahankan
segmen yang tahan crash dan menyusun ulang sesi; **Discard** menghapusnya.

### Ekspor PDF jatuh ke blok kode

Tipe diagram mungkin tidak didukung atau rusak. Satu peringatan dicatat dan PDF
tetap selesai dengan fallback bergaya. Coba preset Editorial Flowchart atau tipe
Mermaid yang didukung.

### Di mana log tersimpan?

`error.log` di samping `YTTranscript.exe`. Berkas dibuat hanya saat peringatan
atau error pertama, isinya dideduplikasi, dan setiap baris dibersihkan dari
rahasia.

---

*Tangkapan layar dihasilkan secara deterministik dari mode demo offline oleh
`scripts/capture_user_guide_screens.mjs` (perkakas pengembangan, tidak pernah
dipaketkan). `docs/screenshots/manifest.json` mencatat commit aplikasi, viewport,
faktor skala, parameter rute, dan ukuran berkas untuk set ini.*
