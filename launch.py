"""Local launcher with reproducible setup, health checks and browser opening."""
from pathlib import Path
import os, sys, subprocess, time, threading, webbrowser, urllib.request, json

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
PORT=int(os.getenv('PORT','8000'))
URL=f'http://127.0.0.1:{PORT}'

def running():
    try:
        with urllib.request.urlopen(URL+'/api/v1/health',timeout=2) as r:
            return json.load(r).get('name')=='LegalBridge AI'
    except Exception: return False

def main():
    if running():
        print('LegalBridge AI is already running:',URL); webbrowser.open(URL); return
    environment=Path(sys.prefix) if '--use-current' in sys.argv else ROOT/'.venv'
    if '--use-current' in sys.argv and sys.prefix==sys.base_prefix:
        raise ValueError('--use-current requires an activated/explicit virtual-environment interpreter.')
    python=environment/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.exists(): subprocess.check_call([sys.executable,'-m','venv',str(environment)])
    requirements='requirements-ai.txt' if '--advanced' in sys.argv else ('requirements-lock.txt' if sys.version_info[:2]==(3,14) else 'requirements.txt')
    stamp=environment/('advanced-ready' if '--advanced' in sys.argv else 'base-ready')
    if not stamp.exists() or stamp.stat().st_mtime<(ROOT/requirements).stat().st_mtime:
        subprocess.check_call([str(python),'-m','pip','install','-r',requirements]); stamp.touch()
    if '--advanced' in sys.argv:
        os.environ['ENABLE_DENSE']='1'; os.environ['ENABLE_TRANSLATION']='1'
        if not os.environ.get('LEGALBERT_MODEL') and (ROOT/'ml/saved_models/legalbert/config.json').exists(): os.environ['LEGALBERT_MODEL']=str(ROOT/'ml/saved_models/legalbert')
    os.environ.setdefault('HF_HOME',str(ROOT/'models'))
    server=subprocess.Popen([str(python),'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',str(PORT)])
    def open_when_ready():
        for _ in range(90):
            if server.poll() is not None: return
            if running(): webbrowser.open(URL); return
            time.sleep(1)
    threading.Thread(target=open_when_ready,daemon=True).start()
    print('Starting LegalBridge AI:',URL,'| Stop with Ctrl+C',flush=True)
    stopped=False
    try: server.wait()
    except KeyboardInterrupt:
        stopped=True
        server.terminate()
        try: server.wait(timeout=10)
        except subprocess.TimeoutExpired: server.kill()
    if server.returncode and not stopped:
        raise RuntimeError(f'Server exited with code {server.returncode}. Check the terminal error and port {PORT}.')

if __name__=='__main__':
    try: main()
    except (OSError,subprocess.CalledProcessError,ValueError,RuntimeError) as e:
        print('Setup failed:',e);sys.exit(1)

