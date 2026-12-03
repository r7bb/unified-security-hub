# Seeded vulnerable Flask app for the B5 benchmark. Every vulnerable line ends with a USH-SEED marker that names
# its entry in ../expected.json. This code is scanned as data only; it is never imported or run.
import hashlib
import os
import pickle
import subprocess

import requests
import yaml
from flask import Flask, request

app = Flask(__name__)


@app.get("/users")
def find_user(cursor):
    name = request.args.get("name")
    cursor.execute("SELECT * FROM users WHERE name = '" + name + "'")  # USH-SEED: py-sqli-concat
    return cursor.fetchall()


@app.get("/orders")
def find_orders(cursor):
    customer = request.args.get("customer")
    cursor.execute(f"SELECT * FROM orders WHERE customer = '{customer}'")  # USH-SEED: py-sqli-fstring
    return cursor.fetchall()


@app.post("/ping")
def ping():
    os.system("ping -c 1 " + request.form["host"])  # USH-SEED: py-cmdi-os-system
    return "ok"


@app.post("/archive")
def archive():
    subprocess.run("tar czf out.tgz " + request.form["path"], shell=True)  # USH-SEED: py-cmdi-shell-true
    return "ok"


@app.post("/calc")
def calc():
    return str(eval(request.form["expression"]))  # USH-SEED: py-eval


@app.post("/config")
def load_config():
    return yaml.load(request.data, Loader=yaml.Loader)  # USH-SEED: py-unsafe-yaml


@app.post("/session")
def restore_session():
    return pickle.loads(request.data)  # USH-SEED: py-pickle


@app.get("/status")
def upstream_status():
    return requests.get("https://192.0.2.10/status", verify=False).text  # USH-SEED: py-tls-verify-off


@app.get("/download")
def download():
    return open(os.path.join("/srv/files", request.args["file"])).read()  # USH-SEED: py-path-traversal


@app.get("/fetch")
def fetch():
    return requests.get(request.args["url"]).text  # USH-SEED: py-ssrf


def store_password(password: str) -> str:
    return hashlib.md5(password.encode()).hexdigest()  # USH-SEED: py-weak-hash
