// Seeded vulnerable Express routes for the B5 benchmark. Every vulnerable line ends with a USH-SEED marker that
// names its entry in ../expected.json. This code is scanned as data only; it is never run.
const express = require("express");
const childProcess = require("child_process");

const router = express.Router();

router.get("/users/:id", (req, res) => {
  db.query("SELECT * FROM users WHERE id = " + req.params.id, (err, rows) => res.json(rows)); // USH-SEED: js-sqli-concat
});

router.get("/orders", (req, res) => {
  db.query(`SELECT * FROM orders WHERE customer = '${req.query.customer}'`, (err, rows) => res.json(rows)); // USH-SEED: js-sqli-template
});

router.post("/ping", (req, res) => {
  childProcess.exec("ping -c 1 " + req.body.host, (err, out) => res.send(out)); // USH-SEED: js-cmdi-exec
});

router.post("/calc", (req, res) => {
  res.send(String(eval(req.body.expression))); // USH-SEED: js-eval
});

router.get("/greet", (req, res) => {
  res.send("<h1>Hello " + req.query.name + "</h1>"); // USH-SEED: js-xss
});

router.get("/go", (req, res) => {
  res.redirect(req.query.next); // USH-SEED: js-open-redirect
});

module.exports = router;
