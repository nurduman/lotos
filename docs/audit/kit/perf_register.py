import json, urllib.request, sys
def call(m, p, b=None, t=None):
    r = urllib.request.Request("http://127.0.0.1:8765/api"+p, method=m, data=None if b is None else json.dumps(b).encode(), headers={"Content-Type":"application/json", **({"Authorization":"Bearer "+t} if t else {})})
    with urllib.request.urlopen(r) as x: return json.loads(x.read())
out = {}
for key in ("t10k", "t100k"):
    r = call("POST", "/auth/register", {"studio": "Нагрузка " + key, "name": "Директор", "email": f"{key}@example.test", "password": "Passw0rd!x"})
    tok = r["token"]
    tid = json.loads(__import__("base64").urlsafe_b64decode(tok.split(".")[1] + "=="))["tid"]
    for i in range(15):
        call("POST", "/fin/staff", {"name": f"Сотрудник {i}", "salary": 150000 + i * 1000, "percent": 2 if i % 2 else 0}, tok)
    out[key] = tid
json.dump(out, open("tenants.json", "w")); print(out)
