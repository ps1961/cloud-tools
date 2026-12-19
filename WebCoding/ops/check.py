"""Run on the VPS with sudo python3 ops/check.py [--upstream]."""
import sys,json,time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def main():
    opener=build_opener(ProxyHandler({}),NoRedirect())
    def get(path, headers=None):
        with opener.open(Request("http://127.0.0.1:18081"+path, headers=headers or {}),timeout=16) as response:
            return response.read()
    for i in range(12):
        try:
            if json.loads(get("/healthz"))["status"]=="ok":
                break
        except URLError:
            if i==11:
                raise
            time.sleep(1)
    else:
        sys.exit("Health check failed")
    for path in ["/","/api/docs/","/api/account/"]:
        if b'/assets/app.js' not in get(path):
            sys.exit("Missing portal: "+path)
    for path in ["/offer", "/privacy", "/contacts", "/refund"]:
        if b"WebCoding" not in get(path):
            sys.exit("Missing document: "+path)
    for path in ["/admin/check-upstream","/v1/models"]:
        try:
            get(path)
        except HTTPError as e:
            if e.code==401:
                continue
            raise
        sys.exit("Missing authentication: "+path)
    print("Portal OK, gateway and admin authentication required")
    if "--upstream" in sys.argv:
        token=next(l.partition("=")[2].strip() for l in Path("/etc/webcoding/webcoding.env").read_text().splitlines() if l.startswith("ADMIN_TOKEN="))
        result=json.loads(get("/admin/check-upstream",{"x-admin-token":token}))
        print(json.dumps(result,ensure_ascii=True))
        if not result.get("ok"):
            sys.exit(1)


if __name__=="__main__":
    main()
