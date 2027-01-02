# Contribution rules

These rules are not advice. They define how the gallery service is changed. The same
rules apply to every module: server, API contract, workers, tools.

## 1. Branch first, `main` last

```
main                  always deployable, only fast-forward from a verified branch
refactor/<topic>      restructuring, no behaviour change
feature/<topic>       new user-visible work
fix/<topic>           bug fixes
```

Nothing goes to `main` until the suite is green and the change has been exercised on the
test container (`gvtest`). Never push a half-finished branch into `main` "because it is
smaller than it looks".

## 2. Tests are part of the feature, not a follow-up

A change is finished when it ships with:

* unit tests for the logic it adds or modifies (pure functions, filters, parsing, ACL);
* at least one integration test when it touches an HTTP route, a permission boundary or
  the database — integration means booting the real `app.py` and talking to it over HTTP,
  the same way `tests/conftest.py` does it;
* no drop in total coverage.

Coverage target: **80 % or higher**. The gate is `pytest --cov-fail-under=80` and it is
checked in CI on every push. Adding code without tests lowers coverage and therefore
blocks the merge.

## 3. Layout follows the Maven convention

One repository, several modules, each with its own `README.md` and no cyclic imports:

```
api/        request/response contracts, route table, error codes, API version
service/    domain logic: database, scanning, media, events, search, auth, guest, admin
server/     HTTP plumbing: routing, sessions, static files
web/        browser assets
workers/    PC-side indexers (semantic search, faces, video frames)
tools/      backups, APK publishing
tests/      unit/ and integration/
docs/       deployment, diagrams, this file
```

`api` is a leaf: it depends on nothing inside the project and is imported by the others.
`service` never imports `server`. `server` knows both. A module that needs something from
a sibling gets it through the API contract, not by reaching into internals.

## 4. SOLID, in practice

* One reason to change per module. Events and video transcoding must not share a file.
* Extend by adding a handler or a strategy, not by growing an `if` chain in `do_GET`.
* Small interfaces: a function takes the data it needs, not the whole request context.
* No hidden globals for state that tests must reset — pass dependencies in, or expose a
  narrow reset hook used only by fixtures.

## 5. Language

* Code, comments, docstrings, commit messages, READMEs, diagrams: **English**.
* Chat with the owner: Russian.
* User-facing strings stay localized as they are today (`t(ru, en)` in the mobile app,
  Russian labels in the web UI).

## 6. Every module has a README

Short, no filler, answering four questions:

1. What does this module do?
2. Why does it exist — what breaks if it is removed?
3. How do I use it (entry points, environment variables, ports)?
4. What does it depend on?

The root `README.md` is different: it describes the service as a whole — architecture,
request flow, deployment, and how the mobile app talks to it.

## 7. Comments explain why, not what

A comment that repeats the code is noise. A comment that records a decision, a trap or a
measurement is worth ten lines of code. Example of a good one:

```python
# SIGTERM kills the process without running handlers, so coverage data is lost;
# the fixture therefore sends SIGINT.
```
