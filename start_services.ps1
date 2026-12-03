Remove-Item 'D:\project\semantica-v2\tmp_run_services.py','D:\project\semantica-v2\tmp_exec.ps1','D:\project\semantica-v2\tmp_cleanup.ps1' -Force -ErrorAction SilentlyContinue
$env:SEMANTICA_ALLOW_ANONYMOUS='true'; $env:PYTHONIOENCODING='utf-8'
Start-Process -FilePath 'D:\project\semantica-v2\.venv\Scripts\python.exe' -ArgumentList '-m','semantica.explorer','--graph','explorer_e2e_test_graph.json','--port','8000','--no-browser' -WorkingDirectory 'D:\project\semantica-v2' -WindowStyle Hidden
Start-Process -FilePath 'cmd.exe' -ArgumentList '/c','npm run dev' -WorkingDirectory 'D:\project\semantica-v2\explorer' -WindowStyle Hidden
Start-Sleep -Seconds 12
try { 'backend: ' + (Invoke-WebRequest 'http://127.0.0.1:8000/api/health' -UseBasicParsing -TimeoutSec 10).StatusCode } catch { 'backend down' }
try { 'vite: ' + (Invoke-WebRequest 'http://localhost:5173/' -UseBasicParsing -TimeoutSec 10).StatusCode } catch { 'vite down' }
