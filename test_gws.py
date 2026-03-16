import subprocess
import os
import logging
import base64
import json
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logging.basicConfig(level=logging.INFO)

def test_gws_send():
    recipient = "vicky.scaggs@odwc.ok.gov"
    subject = "GWS CLI Test"
    body = "<b>This is a test</b> from the GWS CLI."

    logging.info(f"Testing GWS Raw API to send to {recipient}...")
    
    msg = MIMEMultipart('alternative')
    msg['Subject'] = subject
    msg['To'] = recipient
    msg.attach(MIMEText(body, 'html'))
    
    raw_string = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    payload = json.dumps({"raw": raw_string})
    
    cmd = [
        "gws", "gmail", "users", "messages", "send",
        "--json", payload
    ]
    
    gws_env = os.environ.copy()
    gws_env["GOOGLE_WORKSPACE_CLI_KEYRING_BACKEND"] = "file"
    
    result = subprocess.run(cmd, capture_output=True, text=True, env=gws_env)
    
    if result.returncode == 0:
        logging.info("GWS Dispatch Successful!")
        return True
    else:
        logging.error(f"GWS Dispatch Failed. Error: {result.stderr.strip()}")
        return False

if __name__ == "__main__":
    test_gws_send()
