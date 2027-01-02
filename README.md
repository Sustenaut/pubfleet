# pubfleet

What a control plane runs across many repositories at once: it grades them
(`pubfleet board`), publishes the grades (`pubfleet board-publish`), checks
and reads the owner's state file (`pubfleet state`), keeps their GitHub
variables (`pubfleet variables`), reports which pubrules each pins
(`pubfleet freshness`), and opens their nightly pull requests (the reusable
`nightly.yml`). Everything that runs inside one repository about itself
stays in [pubrules](https://github.com/Sustenaut/pubrules): `sync`, `protect`,
`bump`, and `pubrules nightly`, which makes the nightly's commits in each
checkout.

    pubfleet board --out DIR --repos FILE [--rules FILE] [--replay FILE] [--record FILE]
    pubfleet board-publish --url URL --tenant TENANT [--file FILE]
    pubfleet state --check | --repos-for board|govern|deploy | --discover [--body PATH] [FILE]
    pubfleet variables --check|--apply [--state FILE] [--repos FILE | REPO...]
    pubfleet runners --check|--apply [--state FILE] [--month YYYY-MM]
    pubfleet freshness [--json] (DIR... | --repos FILE [DIR])
    pubfleet cycles --repos FILE [--replay FILE] [--record FILE]
    pubfleet pubrules-api --check
    pubfleet floors --check [--base FILE] | --propose ADVISORIES [--today DATE] | --expired [--write] --repos DIR... | --advisories OUT [--ready] --repos DIR... [FILE]
    pubfleet third-party --locks BASE HEAD --out FILE | --read FILE --out DIR [--minutes M]
    pubfleet --version

## Installing

A control plane lists pubfleet's wheel beside pubrules' in its
`tests/requirements.txt`, and installs the hash-locked set:

    pubfleet @ https://github.com/Sustenaut/pubfleet/releases/download/vX.Y.Z/pubfleet-X.Y.Z-py3-none-any.whl

`pubrules lock` pins both by sha256. pubfleet declares the oldest pubrules it
works with (`pubrules>=` in pyproject.toml); its own `tests/requirements.lock`
pins the pubrules it is tested with.

## What pubfleet takes from pubrules

pubfleet uses pubrules as a library, and copies none of it: the board grades a
repository's protection against pubrules' own ruleset, and a copy would drift
from it. pubrules never imports pubfleet and names nothing of it. pubfleet
offers no `sustenaut.sync` or `sustenaut.bump` hook, so pubrules never loads it
into its own process.

It imports only from pubrules.api, the surface pubrules holds steady (pubrules'
own suite fails when that surface changes), never from pubrules' internal modules.
These are all the names it takes, which `tests/features/pubrules.feature`
holds it to, and which the installed pubrules.api must export:

- the standard's protection: `pubrules.api.protection_entry`, `pubrules.api.ruleset`,
  `pubrules.api.tag_ruleset`, `pubrules.api.ruleset_differences`,
  `pubrules.api.on_default_branch`, `pubrules.api.on_release_tags`;
- a repository's pubrules.json, read from GitHub: `pubrules.api.remote_config`,
  and the integrations Caller it reads through, `pubrules.api.github_caller`
  (every GitHub call goes through `integrations.clients.gh` on that Caller,
  see `src/pubfleet/github.py`);
- the repos file: `pubrules.api.read_repos`, `pubrules.api.repo_entries`;
- the variables block's shape and defaults: `pubrules.api.VARIABLES_BLOCK`,
  `pubrules.api.variables_problems`, `pubrules.api.variable_name_problem`,
  `pubrules.api.variable_defaults`;
- the pins the board and freshness read: `pubrules.api.ANY_OWNER`,
  `pubrules.api.AT`, `pubrules.api.VERSION`, `pubrules.api.RELEASE_PIN`,
  `pubrules.api.PUBRULES_LOCK_PIN`, `pubrules.api.pinned_pubrules`,
  `pubrules.api.PUBREL_VERSION_INPUT`;
- the standard freshness judges by: `pubrules.api.conform`, `pubrules.api.version`;
- the advisory floors: `pubrules.api.floors_problems` (the floors file's shape, which
  pubrules reads in every repository), `pubrules.api.locked_copies`,
  `pubrules.api.in_affected_range`, `pubrules.api.version_key` and
  `pubrules.api.fixes_waiting`, for `pubfleet floors`;
- raising a repository to them, for `pubfleet heal floors`: `pubrules.api.raise_floors`,
  `pubrules.api.copies_below`, `pubrules.api.newest_fix`, `pubrules.api.newest_parents` and `pubrules.api.change_npm`, what
  they answer with (`pubrules.api.RaisedFloors`, `pubrules.api.LeftCopy`,
  `pubrules.api.CopyBelow`, `pubrules.api.LockedCopy`), and every cause a copy is left for,
  `pubrules.api.FLOOR_CAUSES`;
- `pubrules.api.confined`, for the files a command is given.

A name pubfleet wants beyond these is a sign the code belongs on one side or
the other, not a reason to widen the list.

`src/pubfleet/pubrules-api.txt` records the shape of each of these names in the
pubrules pubfleet is tested with (a function's signature, a class's bases and
public methods, a pattern's text and flags, a constant's value, as pubrules'
own `tests/fixtures/api.txt` writes them), and `tests/features/pubrules.feature` holds it to the
imports and to the locked pubrules.

    pubfleet pubrules-api --check

compares it with the pubrules installed beside pubfleet and fails on a name it
lacks or a shape that differs. pubrules' suite fails on a change to its api, but
a release can still carry one deliberately; this is what keeps the nightly from
running pubfleet on a pubrules it was not tested on.

## The release board

    pubfleet board --out DIR --repos FILE [--rules FILE]

grades every repository the repos file (or the two lists) names, public and private, A to E for
quality, security and delivery, and writes `DIR/board.json` and a static
`DIR/index.html`: no scripts, rows worst first, each grade a dot in
SonarQube's colours whose breakdown opens on hover or keyboard focus. It
only reads, and keeps nothing between builds. `GITHUB_TOKEN` (or
`GH_TOKEN`) is the token it reads GitHub with; `SONAR_TOKEN`, when set,
reads private SonarQube Cloud projects.

The rules are [`src/pubfleet/board/rules.json`](src/pubfleet/board/rules.json),
applied by `rules.py`; `--rules FILE` reads others, such as a client's.
A repository can be graded on what its users depend on: give it a `profile` in
state.json (`package`, `service`, `data` or `tool`; the repos file's
`profiles`). Its profile says whether Sonar, each kind of tool and each
delivery notch count, and whether Quality takes a letter at all (not for
`tool`); the other gaps are listed as upkeep or notes and take no
letter, and only open issues labelled `bug` or `security` count. Without a
profile a repository is graded on everything below.

Each grade is a starting letter less one letter per notch, never below E,
with every notch listed; the overall grade is the worst of the three.

- **Quality** starts at SonarQube Cloud's worse rating of reliability and
  maintainability, **Security** at its security rating. With no analysis,
  each starts at A and takes a notch. Then each other tool with findings
  takes one: a CI job on main's last run that failed (format and lint,
  tests, functional and browser tests, MSRV, fuzzing, cross builds and
  toolchains for Quality; the dependency audit, OSV-Scanner and dependency
  review for Security), open Dependabot, code scanning or secret scanning
  alerts, and an OpenSSF Scorecard under 7 for a public repository.
  Alerts that are switched off are listed with no notch.
- **Delivery** starts at A and takes a notch for each of: a pinned pubrules
  or pubrel behind its latest release; not integrated with pubrules
  (services) or with pubrules and pubrel (packages, which have a
  release.json); for a service, no observability (its health URL does not
  answer) and no continuous live testing (its live-test workflow not green
  in the last 24 hours); no release (a package's tag, a service's
  production deploy) in two months; any open issue (pull requests aside);
  no nightly (not governed, and no `nightly.yml` run in two days);
  protection that differs from what `pubrules protect --check` wants, or no
  ruleset at all on a private repository GitHub's plan gives none; and a
  red last CI run on main. A fact the board could not read takes its
  notch: a board that cannot see does not grade green.

A service declares what its observability and live testing are in its
`pubrules.json`:

```json
"live": { "health": "https://example.eu/health", "test": "live.yml", "deploy": "deploy.yml" }
```

`health` is the URL that must answer, `test` the scheduled workflow that
tests the live site, and `deploy` the workflow whose successful runs are
its production deploys (`deploy.yml` by default).

Each source has one connector in `src/pubfleet/board/connectors/`, and
nothing else reads it: `lists` (the two lists), `github` (the REST API:
visibility, pubrules.json, release.json, the lock and workflow pins,
rulesets, releases, issues and alerts), `actions` (runs and jobs on main,
nightly, live-test and deploy runs), `sonarcloud` (project `OWNER_REPO`),
`scorecard` (public repositories) and `live` (the health URLs). Each
query is a named method, and each call is recorded with its connector,
method, endpoint and time: board.json lists every call, and links every
fact and every notch to the calls it rests on, which the breakdown names.
`--record FILE` keeps every response, and `--replay FILE` builds from
such a file instead of the network.

[`board.yml`](.github/workflows/board.yml) is the reusable workflow: it
checks out the caller, installs what its `tests/requirements.lock` pins
(wheels only, by hash: the caller's own pubfleet and pubrules),
runs `pubfleet board` with the caller's read-only `token` and its `repos` input
(the repos file itself, as JSON), and uploads board.json and index.html as the `board` artifact, kept 90 days. It
deploys nothing.

## The repos file

Which repositories pubfleet and `pubrules protect` act on comes from outside them, in one file, whose format is pubrules' (`pubrules.repos`):

```json
{ "repositories": [
    { "repo": "example-org/some-tool", "protect": true, "govern": true, "project": "tools" },
    { "repo": "example-org/some-site", "protect": true, "govern": false }
] }
```

`protect` says it should carry pubrules' rulesets, and `govern` that a nightly
keeps it current; each is false when left out. `project`, optional, labels it on
the board. How a repository is protected stays in its own `pubrules.json`'s
protect block. `pubfleet board --repos FILE`, `pubrules protect [--check] --repos
FILE` and `pubfleet freshness --repos FILE [DIR]` read it (freshness reports the
governed ones, each checked out at `DIR/<name>`), and the reusable `board.yml`
and `nightly.yml` take its contents as a `repos` input.

    pubfleet board-publish --url URL --tenant TENANT [--file FILE]

keeps a board (by default `site/board.json`) in a storage tenant, for a job whose
logs must stay quiet: it prints no repository's name. It uploads only if a fact or a grade
differs from what the tenant's `board` head names, then moves the head, conditionally, so
a move by someone else fails the run. It signs in with the GitHub Actions job's OpenID
Connect token, for the audience that is the URL's host name, so the job needs `id-token:
write` and no secret, and the tenant must let that job write.

### State files

    pubrules state --check [FILE]
    pubrules state --repos-for board|govern|deploy [FILE]
    pubrules state --discover [--body PATH] [FILE]

`--check` checks a state repository's `state.json` (by default in the working directory),
which a control plane keeps for one GitHub owner, and `--repos-for` prints the repos file
for one of its roles:

```json
{ "owner": "example-org",
  "repos": {
    "some-tool": { "project": "tools", "board": true, "protect": true, "govern": true },
    "some-service": { "board": true, "protect": true, "govern": true, "deploy": true }
} }
```

`--discover` adds the owner's repositories the file does not list yet, archived ones
and forks left out: each on the board, protected when its own `pubrules.json` has a protect
block (which `--check` requires of protect), and not governed, with no project and no
deploy. It rewrites the file as state files are kept (two-space JSON, repositories in name
order), prints how many it added, and with `--body` writes a pull request's description:
each one added, its visibility and why protect is on or off, and the listed repositories
that are archived or gone, which it never removes. A state repository's nightly runs it
and opens that pull request for an operator to merge.

`deploy`, optional and false when left out, marks a repository the convergence
engine walks: the state says whether, and the repository's `pubrules.json` deploy
block says how. `queue`, optional and false when left out, lets the nightly merge
a green pull request in a governed repository whatever merging does there: one that deploys
on merge, releases no package, or has no merge queue, which it otherwise leaves for a
person (The nightly); the repos file carries it as `"queue": true`.

It checks the file's shape, then through `gh` that each repository exists under
the owner, that each with `protect` has a sound protect block, and that each with
`deploy` has a deploy block. `gh` needs a
token that can read every repository named, which a workflow's own
`GITHUB_TOKEN` can't. It builds nothing, so it suits being a state repository's
one required check.

`automerge`, a block of the state file beside `repos`, optional: `{"terraform": true}` lets a
pull request merge by itself where merging applies Terraform. Left out or false, a person merges
in those repositories, whatever `queue` says (`pubfleet merges`, The nightly).

### Variables from a state file

    pubfleet variables --check|--apply [--state FILE] [--repos FILE | REPO...]

A repository's GitHub variables that aren't secret can live in the state file, so a
change to one is a reviewed pull request with a history. The repository's own
`pubrules.json` declares only their names (pubrules' `sync --check` checks that block's shape), and may name the workflow that reads them,
to run once one changes:

```json
"variables": { "names": ["SOME_SETTING", "SOME_MAP"], "deploy": "deploy.yml" }
```

The state file gives their values, under the repository:

```json
"some-tool": { "board": true, "protect": true, "govern": false,
  "variables": { "SOME_SETTING": "a string", "SOME_MAP": { "some-key": "some-value" } } }
```

A string goes to GitHub as it is; anything else is JSON, kept structured in the state
so that a diff shows the entry that changed, and sent compact, in the file's order. A
JSON value matches what GitHub holds if that parses to the same thing. `state --check`
refuses a name the repository doesn't declare, and an empty value.

`--check` changes nothing: it prints how each repository's variables differ, a diff of
the changed entries for JSON, and fails when one does, which suits a pull request's
plan and a nightly drift report. `--apply` sets those that differ, each value on
`gh`'s standard input, and then runs the repository's `deploy` workflow on its default
branch, once. Both act on every repository the state gives variables, those named, or
those a repos file lists, and neither touches a variable the state leaves out nor
removes one. The token needs to read the repositories' contents and variables, and for
`--apply` to write variables and run workflows (the Variables and Actions permissions,
for a GitHub App).

A repository's block of version 2 (pubrules 0.49.1) may give a name a `defaults`
entry, the constant its code falls back to when the variable is unset or empty. A
state value equal to that default is then satisfied with GitHub holding nothing, or
an empty value, so nothing is set; pubfleet says so as information only, never as a
failure, since the state need not give it. A null default is no value: a state value
for that name still has to be set. A default compares as the state's values do, as
GitHub would hold it.

### The access block of a state file

A state file may hold an `access` block: who may do what in the team realm, which the
convergence engine keeps Keycloak to. It is pubdeploy's block, checked by `pubdeploy
access-check`; `pubfleet state --check` takes it and leaves it alone.

### The ci block of a state file: where private repositories' CI runs

    pubfleet runners --check|--apply [--state FILE] [--month YYYY-MM]

```json
"ci": {"version": 1, "private-runner": "my-runners", "runners": ["my-runners", "ubuntu-latest"],
       "billing": "https://github.com/organizations/OWNER/settings/billing", "included-compute-usd": 18}
```

pubrules' workflows run the jobs on a repository's `ci.runs-on` default on the label the
organization variable `CI_RUNS_ON` holds when a run starts, where it is `ubuntu-latest` or a
label that repository's runs-on names (pubrules' README). `pubfleet runners` keeps that
variable to `private-runner`, visible to private repositories only, so moving every private
repository between the owner's runners and GitHub's is one pull request to the state file.
`private-runner` must be one of `runners`, and `billing` the owner's billing page;
`pubfleet state --check` refuses anything else. `--check` prints how the variable differs and
fails; `--apply` creates or updates it. Both then print what the private repositories'
Actions cost in the month (GitHub's usage report, its Actions rows for the owner's private
repositories: public ones are free), against `included-compute-usd` where given, and the
billing page. A report that can't be read is said and fails nothing. The token needs the
organization permissions Variables (write, for --apply) and Administration (read). The block
moves into pubforge with the rest of an owner's GitHub state.

### The SLA block of a state file

A state file may hold an `SLA` block: how soon each service's calls must reach the call
log, how soon its silence is found, and how soon it is expected back when its address
stops answering. Its tiers are org
configuration, named by the owner and defined once; each service of the state names the
tier of each of its senders and of its address. pubfleet owns the block and is its one
schema (`pubfleet.sla`):

```json
"SLA": {"version": 3,
        "tiers": {"tight": {"deadline_seconds": 30, "heartbeat_seconds": 60, "misses": 2, "recovery_minutes": 20},
                  "idle": {"deadline_seconds": 28800, "heartbeat_seconds": 3600, "misses": 3},
                  "on-demand": {"deadline_seconds": 120}},
        "services": {"release-controlplane": {"senders": {"app": "tight"}, "uptime": "tight"},
                     "business-plan": {"senders": {"plan": "on-demand"}, "uptime": "tight",
                                       "address": "https://plan.example.eu/healthz"}},
        "repositories": {"monitoring": "monitoring", "observability": "observability"}}
```

A tier has `deadline_seconds`, and maybe `heartbeat_seconds` (how often a quiet sender
says it is alive; a tier without one has no heartbeat and no alarm for silence), `misses`
(heartbeats missed in a row before the alarm, at least 2, 2 when left out) and
`recovery_minutes` (how soon a service whose address stops answering is expected back:
half of it to notice, which sets how often the address is checked, and half to restore it,
which its deploys and the person who starts them have to fit in). A tier with
`heartbeat_seconds` and no `deadline_seconds` is heartbeat-only, for a sender that writes
no call log (observability's node probe, for itself): its senders get the absence alarm
and nothing else, no variables and no OBSERVABILITY_SENDERS entry. A service's `uptime`
names a tier with `recovery_minutes`; its `address` is the https URL checked, else
https:// and its deploy's host. Its `project` (its own name when left out) labels its
uptime check's alert, which a bill can later be drawn from. A service that names a project
other than its own name, such as a customer's site, need not be a repository of the
state's; it then gives its `address`, as it has no deploy host, and no senders, as it has
no repository to give their variables to:

```json
"schryer-eu-share": {"senders": {}, "uptime": "idle", "project": "schryer-eu",
                     "address": "https://share.schryer.eu/share/healthcheck"}
```

A service of `"kind": "node"` is a project's machines: its senders are the nodes,
whose heartbeat observability's node probe writes, labelled with the service's name
(`-` as `_`), for each node that passed its checks. It need not be a repository of the
state's, is given no variables, is left out of `OBSERVABILITY_SENDERS`, and takes no
`uptime` or `address`. Name it as its project, so its alerts are labelled by it:

```json
"schryer-eu": {"kind": "node", "senders": {"photos": "node", "viewer-un65u": "idle"}}
``` A block of an older version is read through the
transformers, one a version, chained to the latest.

Version 2 also names its `repositories` by role: `observability`, which is given
`OBSERVABILITY_SENDERS` and `OBSERVABILITY_SERVICES`, and `monitoring`, the repository whose collector reads
`pubfleet sla --derive` into its selection files and which is given no variable.
Version 1's transformer names `shared-infra` and `observability`, where they were.
Version 3 has `recovery_minutes` where version 2 had `uptime_minutes`, the time to notice
alone; its transformer doubles it, so the checks stay as they were.

From it pubfleet derives:

- each sender's absence alert: `misses` × `heartbeat_seconds` and a margin of 180 s;
- each address's uptime check: every 1, 5, 10 or 15 minutes, the longest at most half
  the time to notice, half the tier's `recovery_minutes`, from three regions, alarming once two of them fail two
  runs in a row;
- the GitHub variables: each service's `CALL_LOG_DEADLINE_SECONDS`, the tightest of its
  senders', its `CALL_LOG_METRIC_SECONDS`, the tightest `heartbeat_seconds` of its senders
  that have one (the heartbeat metric's interval, integrations' `heartbeat`), observability's
  `OBSERVABILITY_SENDERS`, every sender `on-demand`: Cloud Monitoring's absence alert watches
  a sender with a heartbeat, so observability's `sender_silent`, which judges by the call
  log's files, expects none, and a sender with a deadline may write a file only when it
  has calls; and observability's `OBSERVABILITY_SERVICES`, every service of the block with its
  `repository` (null for one that is none of the state's), `project`, `kind`, its `uptime`
  (`tier`, `address`, `recovery_seconds`, within which it is expected back, and the
  `seconds` within which it is found down) and its `senders`
  (each its `tier`, and the `seconds` after which its silence is found), so a page can say
  which service a signal is about. The monitoring repository is given no variable: its collector splits
  `--derive`'s output into its selection files, which its Terraform reads. A tier's
  `heartbeat_seconds` is its Cloud Monitoring metric's: the call log's file heartbeat, `CALL_LOG_HEARTBEAT_SECONDS`, a file in storage
  each time, is never derived, and stays a plain variable of the state while there is one.
  `pubfleet variables` gives them as it gives the state's own; the state may not set one
  of them beside the block, and a repository that doesn't declare one yet is not given it;
- the budget: uptime runs a month (each region's run is one) and the heartbeats' metric
  bytes (8 a point, each replica its own) against Cloud Monitoring's free 1 million runs
  and 150 MiB.

`pubfleet state --check` refuses a block of the wrong shape, one naming a service the
state doesn't list and no other project, one giving such a service senders, numbers Cloud Monitoring can't take, and one past a free tier.
`pubfleet sla --derive` prints everything derived as JSON, for the monitoring repository's
collector (`--offline` reads no pubrules.json, so every uptime service needs an address),
and `pubfleet sla --budget` the budget alone, failing past a free tier. `--replicas
SERVICE/SENDER=N` counts a sender run N at once (1 by default).

## Dependency cycles

    pubfleet cycles --repos FILE [--replay FILE] [--record FILE]

reads every repository the repos file names, public and private, through the
board's github connector (`GITHUB_TOKEN` or `GH_TOKEN`, contents read), builds
their dependency graph, test time included, and fails on any cycle in it. What a
repository is: the names its pyproject.toml, Cargo.toml, package.json and
release.json give it. What it needs: pyproject.toml's `dependencies` and
`optional-dependencies`; `tests/requirements.txt` and
`tests/requirements-pubrules.txt`, by name or by release wheel URL; Cargo.toml's
`dependencies`, `dev-dependencies` and `build-dependencies`, by name or git URL;
package.json's `dependencies` and `devDependencies`, by name or GitHub URL.

Three kinds of edge are left out, because they are the tools that build, check
and deploy a repository, the tools' own repositories included, and counting them
would make each tool a cycle with what it uses: the `pubrules` and `pubdep` lines
pubrules' managed `tests/requirements-pubrules.txt` writes, the deploy providers'
lines in the same file, and workflow `uses:` pins. A repository whose code imports
one of them declares it in pyproject.toml, and that edge counts. `tests/requirements.lock` is read too: a
listed repository's package it pins that nothing declared explains is reported
as undeclared, but is not an edge. Each cycle prints as `a -> b -> a`, with the
file and line of each edge; a cycle, or a file that could not be read, exits 1.
`--record` and `--replay` work as the board's do.

## The next wave of releases

`pubfleet waves --next --repos FILE --ready DIR [--only PACKAGE | --wave FILE] [--out FILE]` finds the next wave of the
night's releases for pubrules' release-wave workflow. DIR holds one JSON file per
repository, `{"repository", "sha", "package", "ready"}`, where `ready` is what `pubrel ready
--json` printed on that commit and `package` is release.json's `name`.

- A repository is **due** when its report is ready, holds no failure, plans its package and
  gives a plan SHA-256.
- The next wave is every due repository none of whose dependencies, however far down, is
  due (the graph is `pubfleet cycles`'). Those release first; the nightly's bump moves the
  pins, and the repositories that need them are due in a later wave. Two due repositories
  that need each other both wait. A wave holds at most 32 packages.
- `--only PACKAGE` makes it a wave of that package alone, whatever else is due. Its code is released
  with the versions its own lock names, which are released already and which its checks ran with;
  the order is for bringing everything up to date. One that is not due is refused with the reason
  and exit 1.
- It writes the body the convergence engine's `POST /waves` takes,
  `{"packages": [{"repository", "package", "version", "sha", "plan_sha256"}]}`, and says on
  stderr why each other repository is not due or waits. A report it can't read, a repository
  the repos file doesn't list, or one it can't read from GitHub writes an empty wave and exits
  1, since the graph is then unknown. The engine refuses an empty wave, so release-wave.yml
  posts nothing for one.

With `--wave FILE` in place of `--only`, it finds the next tier of a wave a person approved as one list. FILE is
`{"packages": [{"repository", "package", "sha", "outcome"}]}`, where `sha` is main's commit at the start and
`outcome` is `waiting`, `released`, `nothing`, `failed`, `moved` or `left-out`.

- Only a `waiting` package can be in a tier, so each is tried once, and only at the commit the list names.
- A package of the list that isn't released holds back every one that needs it, unless it turned out to have
  `nothing` to release. One that isn't on the list, such as one that became due since, holds back nobody.
- The output also has `out`, the waiting packages that can't go in this wave any more, and `held`, those that
  wait for another or that no report came for, each as `{"repository", "package", "why"}`. One of `out` also has the `outcome`
  the list gives it from then on. When `packages` is empty, the wave is over.

`pubfleet waves --scope PACKAGE --repos FILE` prints which repository a wave of that package has to
look at, as a JSON array: the one that releases it. No other can change whether it goes, so `pubrel
ready` needs to run in no other. It exits 1 and prints none when no listed repository, or more than
one, is known to release the package.

## Freshness

    pubfleet freshness [--json] DIR...
    pubfleet freshness [--json] --repos FILE [DIR]

reports, for each checked-out repository, the pubrules its lock pins, whether it
is the installed one, whether it conforms to that pubrules' standard, and its
open exceptions: one Markdown table, also appended to the GitHub step summary
when there is one. With `--repos` it reports the repositories the file marks
to govern, each checked out at `DIR/<name>`, and says which are not checked
out. It reads; it changes nothing. Moving a repository to a pubrules is `pubrules
bump`'s, and the nightly's.

## Third-party updates

A release can do something its predecessor couldn't, such as start a program or run a
script when it is installed. [`third-party.yml`](.github/workflows/third-party.yml) says so
on the pull request that brings it. A repository calls it from a workflow of its own:

```yaml
name: third-party
on: pull_request
permissions: { contents: read }
jobs:
  report:
    uses: Sustenaut/pubfleet/.github/workflows/third-party.yml@COMMIT # vX.Y.Z
```

The run's summary lists each version that no lock of the base has (npm, PyPI and
crates.io), with what `pubdep external` finds it can do that the one it replaces couldn't,
and where npm's record of a release differs from its package.json. It also has what `pubdep
source` finds of where a release comes from: rebuilt by Google's OSS Rebuild, in the
project's public repository, or unexplained. A file that was in the source and isn't any
more is one to look at. Sources are looked for in the first half of the time only, so that
every version is still read. What could not be fetched, checked or read in 15 minutes is listed as not read, with why. What the locks
don't tell is a note: a lock it can't read, a package from another address than its
registry's, a version that isn't new but has a hash it didn't have. The whole report is
the artifact `third-party-report`, kept 90 days. It says nothing of GitHub Actions,
container images, or a release's other wheels, such as those for another system or
Python, and never that a version is safe.

It is for a person to read and blocks nothing: don't make it a required check. The nightly
doesn't wait for it either, by the name of the calling workflow, so keep `third-party`.

An archive may have been written to attack what reads it. So one job compares the locks
with `pubfleet third-party --locks`, which opens nothing else, and a second fetches and
reads with `--read`, holding no token, no secret and no checkout of the repository. Only
bytes with a hash the lock gives are opened, each pair in two processes of its own with a
limit on their time and memory: one finds the source and reads no code, and one reads the
code and asks nobody anything. Our own packages are left out.

## The nightly

[`nightly.yml`](.github/workflows/nightly.yml) runs over the repositories its
`repos` input marks to govern, called from a control plane's own schedule. It
has no schedule of its own. Run by hand, it takes the same `repos` input. A
caller passes the secrets `client-id`, `app-key`, `notify-token` and
`notify-user`, and the `pubfleet` input names the repository whose latest
release supplies the wheel and the scripts in `.github/nightly/`.

Its report job checks each governed repository out and runs `pubfleet
freshness` into the summary. Its update job then keeps one pull request per
repository, on its `pubrules-nightly` branch: `pubrules nightly`, in the checkout, commits the moved pub* pins, the
audited crate updates, the npm updates and the re-locked Python requirements,
and writes the body. What those commits hold, and the `update` and `security`
settings a repository's `pubrules.json` gives them, are pubrules' (its README,
"The nightly"). An open pull request is updated, never a second one opened,
and left alone when the night brings nothing new. When its CI fails, the pins
are tested alone: if they pass, the dependency commits are dropped.

**Updated code and the key.** A pass runs the code of packages it has just moved (npm, cargo,
pip), so that code never shares a job with the App's key. Each repository has jobs of its own
([`nightly-repository.yml`](.github/workflows/nightly-repository.yml)), so one that waits for its CI holds no other, and
each pass is two of them:

| | Makes the commits (`nightly-make.yml`) | Lands them (`nightly-land.yml`) |
|---|---|---|
| Has | a token that reads that repository for an hour | the App's key |
| Runs | `pubrules nightly`, `pubfleet heal floors` and what they start (`update-make.sh`, `security-make.sh`) | git, GitHub's API and pubfleet, from its release and lock, with no cache (`update.sh`, `security.sh`) |
| Gives | its commits and the text about them, encrypted | the pull request, its merge and the line for the message |

The second job reads what it is given as data (`take` in `.github/nightly/lib.sh`). It takes only
the commits that were named, on main as GitHub has it. It never checks one out, and decides the
branch, the label and whether it merges from GitHub and main's own files. So updated code can
change what a pull request holds and what is said of it. What
is said includes that a repair is on trial, which is known only where the repair is made.

One way from there is still open: a commit that changes `.github/workflows` is pushed like any
other, and GitHub runs it in the repository with that repository's secrets ([#173](https://github.com/Sustenaut/pubfleet/issues/173)).

The first job's token and the key its file is encrypted with are minted just before, in a job that
holds the App's key (`.github/nightly/mint.sh`), and passed on as a called workflow's secrets. A
public control plane's artifacts are public, hence the encryption. Nothing is minted while
GitHub's step debug log is on (`ACTIONS_STEP_DEBUG`), so such a run fails. Don't switch on the
runner's own log either (`ACTIONS_RUNNER_DEBUG`), which no script can see.

The scripts come from pubfleet's latest release, and the workflow from the caller's pin. After a
release that changes how the two fit, as the one that split the jobs, move that pin at once, before
the next pass. An older workflow fails in every repository until then, and says so.

**Merging.** A green pull request is handed on (`hand_on` in `.github/nightly/lib.sh`), so
that a person's only step is to approve a release. Where the repository releases its one
package by label (`ci.release.label` in its `pubrules.json`, the name in `release.json`)
and the pull request carries a change row, it is labelled `release-<name>`, whose merge
asks the convergence engine for that release. Then it is merged, and only as it was
tested: through main's merge queue, pinned to the commit CI passed (`enqueuePullRequest`
with `expectedHeadOid`), or, where main has no queue (a private repository's), at that
commit. The nightly merges in two kinds of repository
(`pubfleet merges [--queue true|false] [--automerge JSON]`, run in the repository, says which it
is: it exits 0, or prints why a person merges there and exits 1; `pubfleet.merging.answer` is the
same rule for a program):

- one that releases a package (it has a `release.json`), deploys nothing on merge (no
  `deploy` block, not `kind` service) and has a merge queue;
- any whose entry in the state file says `"queue": true`. Its merge may deploy: the
  entry is the standing approval of that.

Where a workflow calls pubhost's reusable `terraform.yml`, merging applies Terraform, and a person
merges in either kind until the state file's `automerge` block turns that on.

Any other is left for a person, as is one GitHub refuses or the queue drops. A pull
request an earlier night left open, green and with tonight's very change is merged too.
After a merge that deploys, the job waits up to 90 minutes for the runs on the merge
commit (`.github/nightly/deploys.sh`) and fails when one does. Nothing is rolled back. An
image built ahead that fails is only noted when the deploy passed, since it built its own.

**Open pull requests.** Each night, but for a security pass alone, brings the repository's other open pull requests in step
with the versions main has moved to, so they don't come to conflict with it
(`.github/nightly/in-step.sh`). Where main has a commit of the nightly, or of a release
wave's update, that the branch lacks, `pubfleet in-step` merges main into the branch and
settles what conflicts in versions alone:

- a lock (`requirements*.lock`, `Cargo.lock`, `package-lock.json`) package by package:
  main's versions, but for what the branch itself added, moved or took out. Nothing is
  resolved again;
- a manifest, a workflow or a file pubrules writes, where one side changed only versions:
  the other side's lines, with those versions. Where both moved the same one, the newer
  stays, with its checksum.

Where either side took a version back, a person merges: the newer one would silently undo
that.

The branch's CI judges the result, and nothing waits for it. A pull request that conflicts
in anything else is left as it is and named in the message. So are left, unnamed, a bot's,
a release's (`release/*`), one from a fork, one onto another branch and one in the merge
queue. The push is never forced, and one that GitHub refuses is named as failed. A review
still holds where the pull request's own change (`git diff origin/main...HEAD`) is the same
before and after; the commit names the files it settled, which are the ones to look at. Before you push to a branch of yours, fetch it: it may
have this commit.

**Patched images.** A repository with a `patch.yml` has its images scanned and patched by
pubdeploy's `k8s-patch.yml`. Start that before the nightly, in `fleet-runs.json`: a merge then
builds on the patched layers, and `.github/nightly/patches.sh` puts what the same night's run
left for a person in the message. That is a patched image that failed, a version that is not
tried again until a day it names, a fix that has waited over a week for the image it is built
on, and a run that failed, hasn't ended or hasn't been for 36 hours.

**One message.** Each repository's job writes down what it did (`tell` in `lib.sh`), and
once all are done the message job puts it in one message (`.github/nightly/message.sh`):
the counts, then what failed, what one cause holds below an advisory floor (one line for
every repository it holds, with a warning sign from its seventh day), what waits for a
person, what the [outside packages](#third-party-updates) bring, and what merged. With the notify
secrets it is one Slack DM. Without them nothing is sent, and the caller finds the text in
the workflow's output `message`, to send with what it has to say itself.

For the outside packages, `.github/nightly/reports.sh` reads the report on each of the night's
pull requests with a token of its own that can only read, and
`pubfleet third-party --told` counts what it says. The message has how many versions are new,
to look at and not read, each version once however many repositories take it, and names the
first ten to look at. A name there points to the report and proves nothing: whoever published
the package chose it, so one that doesn't look like a name is only counted. Nothing new is no
line. A report that isn't there is a line with the reason: the night ended first, its run
failed, GitHub started no machine for it (as in a private repository without minutes), or it
could not be read.

**The security pass.** Before that, when the `floors` input hands in the fleet's
advisory floors (release-state's `floors.json`, checked with `pubfleet floors
--check`), `.github/nightly/security-make.sh` runs `pubfleet heal floors` on a
`pubrules-security` branch made fresh from main each night, and keeps one pull
request, "Security: advisory floors", that lists the locked copies raised and
those left for a person (a requirement that excludes the floor, a crate cargo vet
does not cover yet, a pinned pubrules older than 0.60.0). A green one
is handed on the same way, labelled for the security release its change row asks for, and
where it merges the bumps follow in the same run. While it is open the update job leaves
them for another night; from its third night open, the message says the bumps wait on it.
A repository where only `floors.json` itself would change gets no such pull request, so its
bumps never wait for one: their own pull request brings the file along.

**Healing.** `pubfleet heal floors FLOORS --rules healing.json` has pubrules raise what an
update alone can raise, then names what holds each npm copy that is still below its floor,
and repairs it where the `healing` input (release-state's `healing.json`) has a rule for
that cause. The loop (`src/pubfleet/healing.py`) knows nothing of floors, which are its
first use (`src/pubfleet/heal_floors.py`):

    {"version": 1, "rules": {
      "floors/exact-override": {"repair": "raise-override", "within": "major", "mode": "propose",
                                "why": "an exact version beats the range the nightly adds"}}}

| Cause | What holds the copy | Repair |
| --- | --- | --- |
| `floors/exact-override` | package.json overrides it at that very version | `raise-override` |
| `floors/pinned-elsewhere` | another file names the same version; in a Dockerfile, a workflow or a manifest the version alone is enough | none: they move together |
| `floors/direct-dependency` | package.json depends on it, and npm refuses an override | `raise-in-manifest`: a version stays a version, a `^` or `~` range a range |
| `floors/parent-package` | its fix is only in a newer major, which a newer version of each package that brings it asks for; package.json names those | `raise-parent`, within `parent-major`: each stays in its own major, and only the copy crosses one |
| `floors/unknown` | none of these | none |
| `floors/newer-major`, `requirement`, `too-new`, `audit`, `unresolved`, `old-pubrules` | what pubrules said | none |

A repair is undone, with everything as it was, when the copy is still below its floor,
another falls below one, a file outside that package.json and its lock changed, or an error
stopped it. What pubrules raised before it stays. After a repair pubrules raises once more,
since npm refuses every override while one of them can't go in.
`change_npm` in pubrules also undoes one that lowers a package, crosses a major or takes a
version that is too new. The modes: `report` changes nothing. `propose` makes the security
pull request a person's to merge, and while it is open that repository's other floors and
bumps wait, so a trial should be short; the bumps' own pull request carries no such repair.
`heal` lets it merge where the nightly merges anyway. A new rule starts at `propose`,
and has earned `heal` after three repairs that a person merged unchanged. The file can only take away: without
it, or where a rule can't be used, the cause is reported with a warning and the ordinary floors go
in. `pubfleet healing --check` refuses such a rule, and one whose `why` names a repository,
since the nightly's logs are public. It should be a required check where the file lives,
and only a person should merge a change to it.

Where the `issues` input names a private repository (release-state), the issues job keeps
one issue there for each cause that held something and has no rule: the packages, their
floors, the repositories and since when, never a line from npm or pip. The next run updates
it when what is held changed, and closes it once the file has a rule for the cause. A repository
whose job failed keeps the rows it had, and a repository that isn't private gets no issue. A rule at
`report` may leave `repair` and `within` out: it records that a person handles the cause.
`floors/too-new` gets no issue, since it goes by itself. The job's token, the App's, may write
issues in that repository and nothing else, so the App needs the permission Issues, read and
write; without it the job warns and opens none (`pubfleet healing --issues`,
`src/pubfleet/healing_issues.py`). A copy counts as held since the day its floor was added.

**Why updates failed.** The loop's second use, `nightly` (`src/pubfleet/nightly_causes.py`),
names, groups and reports, and repairs nothing. `pubfleet nightly-causes` looks at each
failed job, on the pull request and on main after a merge, and at what
`pubrules nightly --result` wrote, never at a log:

| Cause | When |
|---|---|
| `nightly/no-versions` | pip or uv finds no set of versions; what else fails on that pull request is put down to it, but for tests and jobs that never ran |
| `nightly/no-job` | the job failed without a runner or a step, as when an account's included minutes are used up; the pins are then not tried alone |
| `nightly/no-runner` | the job has waited for a runner for over an hour |
| `nightly/tests` | a job that runs tests in pubrules' CI failed |
| `nightly/unknown` | anything else, and the nightly's own job when it stops |

The message says each once, with every repository it happened in, and a red pull request
that is the same as last night's is named again. Where the cause says all there is, the
repository's own line is left out, but not when a check failed beside `no-versions`, which may
have its own reason; `unknown` keeps that line alone. A job cancelled because another failed is not named. The issues work as for
floors, with the repository, the pull request, where it failed and the job's name when it is
one of pubrules' own. A rule can only be at `report`. `nightly/unknown` takes no rule, which
would silence every later one: its issue asks for a name, a cause of its own here, and a
person closes it. A run of one pass alone (`passes`) leaves the other's issues as they are.

**Where floors come from.** `pubfleet floors --advisories OUT --repos DIR...
floors.json` asks OSV, through integrations' `osv.audit`, which advisories affect
each version locked in the checked-out repositories, and writes to OUT those that
may become floors: from a source in `floors.TRUSTED` (GitHub-reviewed GHSA, RustSec,
PyPA; David, 2026-12-15), with a `fixed` event, and not withdrawn. `--propose OUT`
then adds them, and refuses a file holding any other source. The rest are printed
as `alert:` and `withdrawn:` lines; an advisory a floor names that OSV withdrew
since is a `withdrawn floor:` line, to take out by hand, and one OSV would not
answer for is `unchecked:`. The lines carry ids, ecosystems, packages, versions and
sources, never an advisory's text. `--advisories` and `--expired` fail, removing
nothing, when a repository handed in has no locked copy ("check its checkout"):
the caller hands in every governed repository expected to hold locks, decided
from something other than the checkout, since one left out counts as past every
floor. With `--ready`, an advisory whose fix is too new for pubrules to take yet
(less than 6 hours old) is left out too, as a `waits:` line: for floors that are
merged without a person, since the next look finds it again.

**Passes.** The `passes` input picks what one run does, so a control plane can
start each on its own schedule (see "Fleet runs"): `all` (the default) runs the
security pass then the bumps, as above; `security` the security pass alone, and
needs `floors`; `updates` the bumps alone, which still wait while a repository's
security pull request is open. Neither `all` nor `security` opens a security pull request
where only `floors.json` would change, so a new floor redeploys nothing it has no fix for. The `cycles` job runs with `all` and `updates`.

**Which pubrules.** The nightly installs pubrules' latest release, its wheel
checked against the sha256 GitHub gives for it, when `pubfleet pubrules-api
--check` says its `pubrules.api` has the names and shapes the latest pubfleet
release was tested on (see "What pubfleet takes from pubrules"). Otherwise it
goes back to the pubrules that release's `tests/requirements.lock` pins, by hash,
with a warning (`.github/nightly/install.sh`). `pubrules nightly` then moves each
repository to the pubrules it runs as. So a pubrules release reaches governed
repositories the next night with no pubfleet release in between, unless it
changed what pubfleet imports; then it waits for a pubfleet release tested on
it. The `pubrules` input, a pubrules release tag such as `v0.33.1`, installs
that pubrules instead, unchecked and with a warning, for a fix that must go out
at once.

**Dependency cycles.** The nightly's `cycles` job runs `pubfleet cycles` on every
repository the repos input names (see "Dependency cycles" below), reading them
with the nightly app's token for their owner, contents read only. A cycle fails
that job alone; the updates go ahead.

It pushes and opens the pull requests as the **Sustenaut nightly** GitHub
App, which is installed on each owner whose repositories it governs. For each
repository it mints a token for that repository alone, with contents,
pull-requests and workflows write and actions read, which expires within the
hour (`actions/create-github-app-token`). A pass that waits longer than half an
hour, on CI or the merge queue, mints the next one itself
(`.github/nightly/lib.sh`).
The repository variable
`NIGHTLY_APP_CLIENT_ID` (the app's client id) and secret `NIGHTLY_APP_KEY`
(its private key) set it up when run by hand, and `client-id` and `app-key`
when called. Without them it only reports, with a warning.

`.github/nightly/pubrel-version.sh` chooses the pubrel it installs, and pins
each repository's release workflow to: its latest GitHub release if crates.io
has that version, else the newest crates.io has, with a warning.

### Between the tiers of a release wave

`wave-update.yml` moves the repositories that are next in a release wave to the
versions the wave has just released. A control plane calls it, in the run the
convergence engine starts, with the wave's id and tier, the repositories with the
commit of main the wave holds, the released versions and the state's merge
switches. In each repository `.github/nightly/wave.sh` runs `pubrules wave-pins`,
opens one pull request on `pubrules-wave`, and merges it once CI passes, by the
nightly's rule for what merges by itself. It adds no release label. After 45 minutes
of CI, or 18 minutes in the merge queue, it gives up and closes the pull request.
Whatever stops an update, `wave-close.sh` closes what it left open.

The report job then posts each repository's outcome to the engine: `merged`,
`nothing` (it goes on as it is), `red` (CI failed with the new versions) or
`late` (no answer about them). That job alone has the run's identity, and it runs
nothing of a repository. The engine reads every commit it names at GitHub.

## Fleet runs

A state repository's `fleet-runs.json` declares the fleet-wide runs a control
plane starts on a schedule: Sustenaut's convergence engine reads release-state's
and dispatches each run's workflow when it falls due, so the times are a reviewed
pull request and nothing waits on GitHub's `schedule:` trigger, which starts hours
late. A run is one named fleet-wide transformation (the nightly's security pass,
its updates, a later sweep): a workflow, the inputs the dispatch hands it, and when.

```json
{"version": 1,
 "runs": {"security": {"workflow": "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml",
                       "inputs": {"passes": "security"}, "at": ["01:41"],
                       "when": {"changed": ["floors.json"]}, "late_after_minutes": 240},
          "updates": {"workflow": "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml",
                      "inputs": {"passes": "updates"}, "at": ["02:41"], "late_after_minutes": 360}}}
```

`at` is times of day in UTC, narrowed by `days` (`mon` .. `sun`, default every
day); `when.changed` names files in the state repository whose change on main
starts the run too. `late_after_minutes` (5 to 1440, less than the shortest gap
between two times) is how long after a time the run may still start; past it the
time is skipped and said, never run late. A run that only a person starts, such as
a release wave, says `"by_hand": true` and none of these. `asks` names inputs that the
person who starts it may fill in, each with the place its values come from:
`{"package": "due"}` offers the packages that are due. `ref` and `description` are optional;
`branches` names the branches the run pushes in the fleet's repositories, so the CI
it causes there counts in its usage.

`pubfleet fleet-runs --set NAME [--at HH:MM,...] [--days DAY,...|every]
[--late-after MINUTES] [FILE]` changes when an existing run starts and nothing else,
refuses what `--check` would, and writes the file back in one canonical form (sorted
keys, two-space indent): the writer for a person or a scheduler, so each change
committed to git is a small diff. Adding or removing a run stays a person's edit.

`pubfleet fleet-runs --check [--owner OWNER] [--workflows DIR] [FILE]` fails on a
file that breaks any of that; with `--owner`, on another owner's workflow; with
`--workflows DIR` (each workflow fetched to `DIR/OWNER/REPO/PATH` by the caller:
the command reads no network), on a workflow without `workflow_dispatch` or an
input it does not declare. `pubfleet.fleet_runs.slots` and `due` say when a run
falls due, for the control plane that starts it and the rule that notices a time
that passed without one.

## Developing

    make venv         # the hash-locked environment, this checkout installed editable
    make check        # what CI runs: ./pubrules sync --check and the suite

Releases are pubrel's: a code change records what it changes (`pubrel add`),
and `pubrel prepare` cuts the release pull request. `wheel.yml` attaches the
wheel once main has tagged it.

## Licence

Apache-2.0.
