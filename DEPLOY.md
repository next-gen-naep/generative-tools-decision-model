# Deploying Generative NAEP

These steps are written so that a person or a coding agent can follow them exactly. Each step gives the command to
run and what you should see when it worked. Run the commands from a normal user account, not as root.

## 1. Check the machine

| Need | Detail |
|---|---|
| Operating system | macOS on Apple Silicon (tested), or Linux. Linux with an NVIDIA GPU runs at Mac speed; without a GPU it works but takes about 4 seconds per question. Windows should work but is untested. |
| Node.js | 18 or later |
| Python | 3.12 exactly, with its `venv` module |
| Memory | 16 GB |
| Disk | 20 GB free (Python packages, plus about 3 GB of model weights, or 8 GB on Linux) |
| Network | Outgoing HTTPS to pypi.org, huggingface.co and www.nationsreportcard.gov. The app reads NAEP data live. |

Check what is installed:

```bash
node --version && python3.12 --version
```

You should see `v18` or higher, then `Python 3.12.x`. If either is missing, install it.

macOS:

```bash
brew install node python@3.12
```

Ubuntu 24.04 (other Linux versions need Python 3.12 from their own packages or from python.org):

```bash
sudo apt-get update && sudo apt-get install -y git nodejs npm python3.12 python3.12-venv
```

## 2. Get the code

```bash
git clone https://github.com/next-gen-naep/generative-tools-decision-model.git
```

```bash
cd generative-tools-decision-model
```

Run every later command from this folder.

## 3. Set up (once)

```bash
npm run setup
```

This takes 5 to 15 minutes. It builds the Python environment in `~/.naep-jev/venv` (on Apple Silicon also
`~/.naep-jev/mlx-venv`) and builds the two small classifiers in `server/models/`. It worked when the last line is:

```
== Setup done. Start with: ./start.sh (or npm start)
```

If a step fails, the launcher prints `This step failed:` followed by the command, and exits with code 1. Running
`npm run setup` again is safe; it redoes only the parts that did not finish.

## 4. Start it

On your own computer:

```bash
npm start
```

On a server, with no browser and reachable from other machines:

```bash
npm start -- --host 0.0.0.0 --no-open
```

It worked when you see:

```
== Ready: http://localhost:8765  (...)
   Ctrl-C to stop.
```

The command keeps running in the foreground, and Ctrl-C stops the app and every model it started. An agent should
start it in the background and keep its output, then go on to step 5:

```bash
nohup npm start -- --no-open > naep.log 2>&1 &
```

If port 8765 is taken, the app uses the next free port and prints that address on the Ready line instead.

## 5. Check that it works

"Ready" means the web app is up. The models are still loading, and on the first start they download their weights,
which can take up to 30 minutes. Check them with:

```bash
curl -s http://localhost:8765/api/health
```

Wait until these engines show `"ok": true`:

- `von` and `d1`, always;
- `d1-2b-mlx` on Apple Silicon, or `d1-2b` on any other machine.

`decider` is always `false` (it is not used), and so is whichever of the two d1-2B entries this machine doesn't run.

Then ask a real question:

```bash
curl -s -X POST http://localhost:8765/api/compose -H 'content-type: application/json' -d '{"prompt":"Did Texas 8th grade math really drop since 2019?"}' | python3 -c "import json,sys; s=json.load(sys.stdin); print(len(s['tiles']), 'tools; fallback:', s['trace']['fallback'])"
```

It worked when this prints a number above 0 and `fallback: False`. `fallback: True` means the models were not ready
yet; wait a minute and try again.

## 6. Keep it running

To stop it:

```bash
pkill -f generative-naep
```

On a Linux server, run it as a systemd service so that it starts at boot and restarts after a crash. Run step 3 first
as the same user the service runs as, because the Python environment lives in that user's home folder. Save this as
`/etc/systemd/system/generative-naep.service`, changing `User` and the two paths to match your machine:

```ini
[Unit]
Description=Generative NAEP
After=network-online.target
Wants=network-online.target

[Service]
User=naep
WorkingDirectory=/home/naep/generative-tools-decision-model
ExecStart=/usr/bin/node bin/generative-naep.js --no-open
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Then:

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now generative-naep
```

## 7. Putting it on the internet

The app has no login and no HTTPS. To make it public, keep it on its default address (127.0.0.1, which is what the
service above does) and put a web server in front that adds HTTPS. With [Caddy](https://caddyserver.com), the whole
configuration (`/etc/caddy/Caddyfile`) is:

```
naep.example.org {
    reverse_proxy 127.0.0.1:8765
}
```

Only the web server's ports (80 and 443) need to be open to the internet. The model servers listen on this machine
only.

## Reference

**Ports.** Only the app's port is meant to be reached from outside.

| Port | What |
|---|---|
| 8765 | The app (the web page and its API) |
| 8000 | Von, used only by the Compare view |
| 8001 | d1-omni-600M, which answers most of the app's questions |
| 8004 | d1-2B, Apple Silicon build |
| 8002 | d1-2B, regular build (other machines) |

The launcher treats anything already listening on a model port as that model and won't start a second copy, so keep
those ports free for it.

**Where things are kept.**

| What | Where |
|---|---|
| Python environments | `~/.naep-jev/venv` and, on Apple Silicon, `~/.naep-jev/mlx-venv` |
| Model weights | `~/.cache/huggingface/` |
| Classifiers | `server/models/` (built in step 3) |
| Logs, one per server | `.logs/` (`app.log`, `von.log`, `d1.log`, and `d1-2b.log` or `d1-2b-mlx.log`) |
| NAEP data cache | `.cache/naep/` |

**Options.** Pass them after `npm start --`, for example `npm start -- --port 9000`.

| Option | Effect |
|---|---|
| `--host 0.0.0.0` | Let other machines reach the app (default: this machine only) |
| `--port N` | The app's port (default 8765) |
| `--no-open` | Don't open a browser |
| `--no-rows` | Skip d1-2B. Uses about 5 GB less memory, but shows more tools that weren't asked for. |
| `--no-learner` | Show each tool the same way for everyone |
| `--setup` | Set up only, then exit |

**Environment variables.**

| Variable | Effect |
|---|---|
| `NAEP_PYTHON` | Path to the Python 3.12 to use, if it isn't on the PATH as `python3.12` |
| `NAEP_HOME` | Where the Python environments go (default `~/.naep-jev`) |
| `NAEP_ROWS_BUILD` | `mlx` or `pytorch`: which d1-2B build to run (default: `mlx` on Apple Silicon, `pytorch` elsewhere) |
| `D1_DEVICE` | `cuda`, `mps` or `cpu`: force the device for d1-omni and d1-2B (default: the best one found) |
| `HF_TOKEN` | A Hugging Face token. Optional; it only makes the weight downloads faster. |

## When something goes wrong

- **"Python 3.12 is needed".** Install it (step 1), or set `NAEP_PYTHON` to its full path.
- **"ensurepip is not available" or "No module named venv".** On Debian or Ubuntu, install `python3.12-venv`, delete
  `~/.naep-jev`, and run step 3 again.
- **An engine stays `"ok": false`.** Read the end of its log, for example `tail -50 .logs/d1-2b.log`. The usual
  causes are a weight download that can't reach huggingface.co, or too little memory. With too little memory, restart
  with `--no-rows`.
- **The app didn't start.** The launcher prints the last lines of `.logs/app.log`. Look for a port conflict or a
  Python error there.
- **Other computers can't connect (macOS).** The first time it runs with `--host 0.0.0.0`, macOS asks whether
  Python may accept incoming connections. Choose Allow.
- **Updating.** Run `git pull`, then restart. The classifiers rebuild by themselves if their training questions
  changed.

## Other ways to install

These need the same machine setup (step 1), and the checks in step 5 are the same. An installed copy keeps its
classifiers, logs and NAEP cache in `~/.naep-jev` instead of the project folder.

- As a command, without keeping a copy of the code: run `npm install -g github:next-gen-naep/generative-tools-decision-model`,
  then `generative-naep` (it takes the same options).
- As one file: run `npm pack` in a checkout to make `generative-naep-0.1.0.tgz` (4 MB), copy that file to the other
  machine, then run `npm install -g generative-naep-0.1.0.tgz` and `generative-naep` there.
