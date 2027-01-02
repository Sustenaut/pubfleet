# Security

## Reporting a vulnerability

<!-- pubrules:begin report -->

Report it privately through GitHub: [report a vulnerability](https://github.com/Sustenaut/pubfleet/security/advisories/new) (the repository's Security tab, "Report a vulnerability"). Please don't open a public issue for it.

Say which version is affected, how to reproduce it, and what an attacker could do.

<!-- pubrules:end report -->

## Supported versions

<!-- pubrules:begin versions -->

Releases are cut only from `main`, with pubrel. A fix is released as the next version of `pubfleet`. Earlier versions get no separate fixes.

<!-- pubrules:end versions -->

## What pubfleet protects against

The nightly changes many repositories, so each token it makes that can write covers
one repository. A new third-party release waits three days, and a security fix six
hours, before the nightly takes it, so that others can find what is wrong with it
first. A lowest allowed version is raised only on word from a trusted advisory
source, and a state file in the wrong form is refused. Archives of new packages are
read in a job that holds no token, secret or checkout.

The report on those archives informs and blocks nothing, and only repositories that
call it have it. The update job holds the app's private key, which can make a token
for any repository the app is installed on. Without that key the nightly uses
`PUBRULES_BUMP_TOKEN`, which may cover more than one. Whoever can change the control
plane's repository decides what the nightly does. An update that passes a
repository's own tests is merged, so weak tests let a bad one through.

## What is checked

<!-- pubrules:begin checks -->

| CI checks | Pull request | Merge queue | Push to `main` |
|---|---|---|---|
| The tests pass (`make functional`), and the files pubrules manages are current | yes | yes | yes |
| The Python advisories for the locked dependencies | yes | yes | yes |
| OSV-Scanner: known vulnerabilities in the locked dependencies | yes | yes | yes |
| GitHub's review of the dependencies a change adds | yes | yes | no |
| SonarQube Cloud's scan, which on `main` only reports | yes | no | yes |

CI may skip a check that already passed on the same files. CI may also skip checks for a change to only `audit/`, `docs/`, the changelog, change notes and a release's records and version lines, where no code names what changed.

`ci.yml` has these jobs too:

- `release`, on a pull request, runs `pubrel check`, which holds that a change to the code records what it changes and that a release is signed and has the version its changes require. On a push to `main` it tags the version that was released, which it has the right to do.
- `label-release`, on a push to `main`, starts the release that a merged pull request's label asks for.

The other workflows:

- `integrations.yml` runs on a pull request, in the merge queue and on a push to `main`.
- `nightly.yml` runs when a person starts it and when another workflow calls it.
- `outside-packages.yml` (third-party) runs on a pull request.
- `wheel.yml` runs when a release is published and when a person starts it.

Only other workflows start `board.yml`, `third-party.yml` and `wave-update.yml`.

<!-- pubrules:end checks -->

## How a release is made

<!-- pubrules:begin releases -->

`pubrel prepare` makes a release's signed record and a pull request that carries it. The release is tagged once that is merged into `main`. A merged pull request labelled `release-` and the package's name starts the same, once a member of `package-release-squad` approves it.

The release's record is signed with a key release.json lists for `schryer`. release.json names no security check to run as the release is cut. CI audits the locked dependencies before that, on every pull request.

`wheel.yml` builds the wheel from the release's tag and attaches it to the release on GitHub. It uploads the same file to PyPI by trusted publishing, so no PyPI token is stored.

What each release's record holds is in [CHANGELOG.md](https://github.com/Sustenaut/pubfleet/blob/main/CHANGELOG.md).

<!-- pubrules:end releases -->
