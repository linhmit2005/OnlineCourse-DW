from http.server import BaseHTTPRequestHandler, HTTPServer
import subprocess

SSAS_SERVER = r"localhost\SSAS_MULTI"
SSAS_DATABASE = "OnlineCourseCube"

XMLA_PROCESS = f"""
<Batch xmlns="http://schemas.microsoft.com/analysisservices/2003/engine">
  <Process xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
    <Object>
      <DatabaseID>{SSAS_DATABASE}</DatabaseID>
    </Object>
    <Type>ProcessFull</Type>
    <WriteBackTableCreation>UseExisting</WriteBackTableCreation>
  </Process>
</Batch>
"""

class SSASTriggerHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/process-cube":
            self.send_response(404)
            self.end_headers()
            return

        ps_cmd = f'Invoke-ASCmd -Server "{SSAS_SERVER}" -Query @"\n{XMLA_PROCESS}\n"@'
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
        )

        if result.returncode == 0 and "<Error" not in result.stdout:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(f"Process SSAS thanh cong:\n{result.stdout}".encode("utf-8"))
        else:
            self.send_response(500)
            self.end_headers()
            err_msg = result.stderr or result.stdout
            self.wfile.write(f"Process SSAS that bai:\n{err_msg}".encode("utf-8"))

if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 5050), SSASTriggerHandler)
    print("SSAS Trigger Server dang lang nghe tai http://0.0.0.0:5050/process-cube ...")
    server.serve_forever()