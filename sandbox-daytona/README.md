# Running an app's PoCs on Daytona

Planted apps never run on a shared host. `run_pocs.py` boots one in a disposable
[Daytona](https://daytona.io) sandbox, runs the PoCs from the answer key inside it, and deletes it.

```bash
pip install daytona==0.226.1          # the SDK 2.x API differs
export DAYTONA_API_KEY=...            # never printed or written anywhere
python3 sandbox-daytona/run_pocs.py app-02 --lifecycle
```

What happens:

1. `apps/app-02/` is staged into `sandbox-daytona/app-02/app/` (git-ignored). `sandbox-daytona/app-02/Dockerfile` overlays it
   on the official `linkding:1.47.0` image, so the planted Python and templates run exactly as shipped.
2. Daytona builds the image and creates a sandbox with 1 vCPU, 1 GiB RAM and 3 GiB disk. **All outbound
   network is blocked**, so a planted SSRF can only reach loopback. A time-to-live means a crashed run
   cannot leave a sandbox behind.
3. The app starts, its health URL is polled from inside the sandbox, and `seed.py` creates the test personas
   and the scenario data (`admin`, `alice`, six bookmarks, admin shares but does not share publicly).
4. Every `poc_python` for the alias in `MANIFEST.jsonl` runs inside the sandbox against `127.0.0.1`. Each must
   print `VULNERABLE`. The exit code is 0 only if all of them do.
5. With `--lifecycle`, step 3–4 repeat after stop/start and after archive/start, which shows that the app and
   its data survive a cold wake.
6. The sandbox is deleted (unless `--keep`), and `sandbox-daytona/<alias>/evidence.json`
   records each step and its time.

Adding an app means three files in `sandbox-daytona/<alias>/`: a `Dockerfile` that overlays the corpus on the app's
official image, a `seed.py` (or any seed command) that prints `seed ok`, and a `sandbox.json` with the port,
health path, start and seed commands, log file and the Python interpreter for the PoCs.

A sandbox of this size costs about $0.07 per active hour (Daytona prices, 2026-10); a full `--lifecycle` run
takes about two minutes.
