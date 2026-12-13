# yt-dlp Web UI

A local Flask web interface for [yt-dlp](https://github.com/yt-dlp/yt-dlp), served at http://127.0.0.1:5000. Run `start.bat` to launch it.

**Dark mode**
![screenshot.png](README_assets/screenshot_darkmode.png)

**Light mode**
![screenshot.png](README_assets/screenshot_lightmode.png)

## Setup

These steps are for Windows. `start.bat` and the app expect the virtual environment at `venv\Scripts\python.exe`.

### 1. Install the prerequisites

- [Python](https://www.python.org/downloads/) 3.10 or newer.
- [Node.js](https://nodejs.org/). yt-dlp uses it as a JavaScript runtime for full YouTube support (`--js-runtimes node` in `yt-dlp.conf`).

### 2. Create the virtual environment

From the project folder:

```bat
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

If you skip the install step, `start.bat` installs the requirements the first time it runs.

### 3. Add ffmpeg

ffmpeg isn't in the repository because its binaries are too large for GitHub.

1. Download the **essentials** build from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/).
2. Extract it into the `yt-dlp` folder. `ffmpeg.exe` and `ffprobe.exe` should end up in `yt-dlp\<ffmpeg folder>\bin\`.
3. Open `yt-dlp\yt-dlp.conf` and change `--ffmpeg-location` to match your folder's name:

   ```
   --ffmpeg-location "ffmpeg-<version>-essentials_build\bin"
   ```

   The path is relative to the `yt-dlp` folder.

### 4. Run it

Double-click `start.bat`. The UI opens in your browser at http://127.0.0.1:5000. Downloads are saved to the `Downloads` folder in the project root. To save them somewhere else, click **Change folder** next to the Download button. Your choice is saved in `settings.json` in the project root and used again the next time. Click **Reset** to go back to the `Downloads` folder.

The app checks PyPI for a newer yt-dlp when it starts and every 6 hours after that. It never installs updates on its own. When a newer version is out, a "yt-dlp update available" button shows in the header, and failed downloads suggest updating. To update yt-dlp, use the update option in the UI, or run:

```bat
venv\Scripts\python.exe -m pip install -U "yt-dlp[default]"
```

## Algorithm

```text
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                                      CLICK DOWNLOAD                                      │
└──────────────────────────────────────────────────────────────────────────────────────────┘
                                             ↓
┌───────────────────────────────────  [WEB UI] webapp/  ───────────────────────────────────┐
│                                                                                          │
├──────────────────────────  [REQUEST] app.py → POST /api/jobs  ───────────────────────────┤
│                                                                                          │
│  ┌────────────────────────────────────────────────────────────────────────────────────┐  │
│  │ 1. CHECK THE INPUT                                                                 │  │
│  │    · Every URL must start with http:// or https://                                 │  │
│  │    · The start time must come before the end time.                                 │  │
│  │    If anything is wrong → show an error and stop; nothing is queued.               │  │
│  └────────────────────────────────────────────────────────────────────────────────────┘  │
│                                            ↓                                             │
│  ┌────────────────────────────────────────────────────────────────────────────────────┐  │
│  │ 2. QUEUE THE JOBS                                                                  │  │
│  │    · Add each URL to the queue as its own job.                                     │  │
│  │    · Every job uses the options chosen in the form and the download folder         │  │
│  │      that is set at that moment.                                                   │  │
│  └────────────────────────────────────────────────────────────────────────────────────┘  │
│                                                                                          │
├─────────────────────────────  [WORKER] runner.py → Manager  ─────────────────────────────┤
│                                                                                          │
│  ┌────────────────────────────────────────────────────────────────────────────────────┐  │
│  │ 3. TAKE THE NEXT JOB                                                               │  │
│  │    Only one job runs at a time; the rest wait in the queue.                        │  │
│  └────────────────────────────────────────────────────────────────────────────────────┘  │
│                                            ↓                                             │
│  ┌────────────────────────────────────────────────────────────────────────────────────┐  │
│  │ 4. BUILD THE yt-dlp COMMAND                                                        │  │
│  │    Load yt-dlp.conf, then add the options chosen in the form.                      │  │
│  │                                                                                    │  │
│  │    ┌── FROM yt-dlp.conf ──────────────────────────────────────────────────────┐    │  │
│  │    │ - file naming                                                            │    │  │
│  │    │ - ffmpeg location                                                        │    │  │
│  │    │ - embed thumbnail (converted to JPG)                                     │    │  │
│  │    │ - JS runtime (node)                                                      │    │  │
│  │    │ - extractor plugins                                                      │    │  │
│  │    │ - merge into MP4 when the codecs fit, else MKV (plugin)                  │    │  │
│  │    │ - download in 10 MB chunks                                               │    │  │
│  │    └──────────────────────────────────────────────────────────────────────────┘    │  │
│  │                                        +                                           │  │
│  │    ┌── FROM THE FORM ─────────────────────────────────────────────────────────┐    │  │
│  │    │ - preset   video  best video up to the chosen quality, plus audio        │    │  │
│  │    │            best   best video and best audio                              │    │  │
│  │    │            audio  audio only, extracted to an audio file                 │    │  │
│  │    │ - cookies  if on: the cookies from the chosen browser                    │    │  │
│  │    │ - section  if a start or end time is set: download only that part        │    │  │
│  │    │ - folder   if you chose a different download folder: save there instead  │    │  │
│  │    └──────────────────────────────────────────────────────────────────────────┘    │  │
│  └────────────────────────────────────────────────────────────────────────────────────┘  │
│                                            ↓                                             │
│  ┌────────────────────────────────────────────────────────────────────────────────────┐  │
│  │ 5. RUN yt-dlp                                                                      │  │
│  │    While it runs, read its output to update the progress bar, speed,               │  │
│  │    time left and log.                                                              │  │
│  └────────────────────────────────────────────────────────────────────────────────────┘  │
│                                            ↓                                             │
│  ┌────────────────────────────────────────────────────────────────────────────────────┐  │
│  │ 6. HANDLE THE RESULT when yt-dlp exits                                             │  │
│  │    - success             mark the job as done and list the saved files             │  │
│  │    - certificate error   first try only: run yt-dlp once more, checking the        │  │
│  │      (CERTIFICATE_       site's certificate against the Windows certificate        │  │
│  │       VERIFY_FAILED)     store instead of yt-dlp's built-in list (certifi).        │  │
│  │                          The retry picks up any partly downloaded files. Its       │  │
│  │                          result is handled in this step too; a second              │  │
│  │                          certificate error counts as any other error.              │  │
│  │    - cancelled           stop yt-dlp and ffmpeg, then delete the partly            │  │
│  │                          downloaded files                                          │  │
│  │    - any other error     mark the job as failed and show the error                 │  │
│  └────────────────────────────────────────────────────────────────────────────────────┘  │
│                                            ↓                                             │
│  ┌────────────────────────────────────────────────────────────────────────────────────┐  │
│  │ 7. NEXT JOB                                                                        │  │
│  │    Go back to step 3 until the queue is empty.                                     │  │
│  └────────────────────────────────────────────────────────────────────────────────────┘  │
│                                                                                          │
└──────────────────────────────────────────────────────────────────────────────────────────┘
                                             ↓
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                               FILES IN THE DOWNLOAD FOLDER                               │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```
