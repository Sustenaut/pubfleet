Feature: pubfleet floors keeps the fleet's advisory floors file
  release-state's floors.json lists the lowest safe version of a package, with the
  advisories that set it; the nightly hands it to `pubrules floors apply` in every
  governed repository. Its shape is pubrules'. A floor only rises, and goes only
  once no locked copy is below it. The file below has one floor: npm minimatch
  from 11.0.10 (10.0.0 up to 11.0.10 affected, GHSA-minimatch).

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"
    And a file "floors.json" holding:
      """
      {"version": 1, "floors": [{"ecosystem": "npm", "package": "minimatch", "min": "11.0.10", "added": "2026-12-10", "advisories": [{"id": "GHSA-minimatch", "affected": [{"introduced": "10.0.0", "fixed": "11.0.10"}]}]}]}
      """

  # --- The check -----------------------------------------------------------------------

  Scenario: A sound floors file passes the check
    When I run "pubfleet floors check floors.json"
    Then it succeeds

  Scenario: A file pubrules would refuse fails the check
    Given a file "bad.json" holding "{"version": 1, "floors": [{"ecosystem": "go", "package": "x", "min": "1.0.0", "added": "2026-12-15", "advisories": [{"id": "A", "affected": [{"fixed": "1.0.0"}]}]}]}"
    When I run "pubfleet floors check bad.json"
    Then it fails
    And stderr mentions "floor 1: ecosystem must be one of crates, npm, pypi"

  Scenario: A file that is not JSON fails the check
    Given a file "bad.json" holding "{"
    When I run "pubfleet floors check bad.json"
    Then it fails
    And stderr mentions "bad.json can't be read as JSON"

  Scenario: A floor lower than the base branch's fails the check
    Given "floors.json" is kept as "base.json"
    And the floor of "minimatch" in "floors.json" is "11.0.5", fixed there
    When I run "pubfleet floors check --base base.json floors.json"
    Then it fails
    And stderr mentions "npm minimatch: the floor went down, from 11.0.10 to 11.0.5; a floor only rises"

  Scenario: A raised or removed floor passes against the base branch's
    Given "floors.json" is kept as "base.json"
    And the floor of "minimatch" in "floors.json" is "11.0.12"
    When I run "pubfleet floors check --base base.json floors.json"
    Then it succeeds

  # --- Proposing ------------------------------------------------------------------------

  Scenario: An advisory for a package with no floor adds one at its highest fix
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "RUSTSEC-1", "source": "rustsec", "ecosystem": "crates", "package": "serde_json", "affected": [{"introduced": "0", "fixed": "1.0.150"}, {"introduced": "1.0.152", "fixed": "1.0.157"}]}]}
      """
    When I run "pubfleet floors propose advisories.json --today 2026-12-15 floors.json"
    Then it succeeds
    And it prints "added: crates serde_json from 1.0.157 (RUSTSEC-1)"
    And the floor of "serde_json" in "floors.json" was added "2026-12-15" from "1.0.157"
    And "floors.json" is a sound floors file

  Scenario: An advisory with a higher fix joins a floor and raises it
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GHSA-2", "source": "ghsa-reviewed", "ecosystem": "npm", "package": "minimatch", "affected": [{"introduced": "11.0.0", "fixed": "11.0.14"}]}]}
      """
    When I run "pubfleet floors propose advisories.json floors.json"
    Then it prints "raised: npm minimatch from 11.0.10 to 11.0.14 (GHSA-2)"
    And the floor of "minimatch" in "floors.json" names "GHSA-minimatch, GHSA-2"

  Scenario: --check says that an advisory would raise a floor, and raises none
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GHSA-2", "source": "ghsa-reviewed", "ecosystem": "npm", "package": "minimatch", "affected": [{"introduced": "11.0.0", "fixed": "11.0.14"}]}]}
      """
    When I run "pubfleet floors propose advisories.json --check floors.json"
    Then the exit code is 1
    And it prints "raised: npm minimatch from 11.0.10 to 11.0.14 (GHSA-2)"
    And the floor of "minimatch" in "floors.json" names "GHSA-minimatch"

  Scenario: An advisory with a lower fix joins a floor and leaves it where it is
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GHSA-3", "source": "ghsa-reviewed", "ecosystem": "npm", "package": "minimatch", "affected": [{"fixed": "9.0.6"}]}]}
      """
    When I run "pubfleet floors propose advisories.json floors.json"
    Then it prints "joined: npm minimatch at 11.0.10 (GHSA-3)"
    And the floor of "minimatch" in "floors.json" is "11.0.10"

  Scenario: An advisory already in the file changes nothing
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GHSA-minimatch", "source": "ghsa-reviewed", "ecosystem": "npm", "package": "minimatch", "affected": [{"introduced": "10.0.0", "fixed": "11.0.10"}]}]}
      """
    When I run "pubfleet floors propose advisories.json floors.json"
    Then stdout is empty
    And the floor of "minimatch" in "floors.json" names "GHSA-minimatch"

  Scenario: An advisory a floor already names by an alias joins it once, with its source
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "RUSTSEC-7", "aliases": ["GHSA-7"], "source": "rustsec", "ecosystem": "crates", "package": "time", "affected": [{"fixed": "0.3.47"}]}, {"id": "GHSA-7", "aliases": ["RUSTSEC-7"], "source": "ghsa-reviewed", "ecosystem": "crates", "package": "time", "affected": [{"fixed": "0.3.47"}]}]}
      """
    When I run "pubfleet floors propose advisories.json floors.json"
    Then it prints "added: crates time from 0.3.47 (RUSTSEC-7)"
    And it does not print "GHSA-7"
    And the floor of "time" in "floors.json" names "RUSTSEC-7"
    And the floor of "time" in "floors.json" came from "rustsec"

  Scenario: An advisory with no fixed version proposes nothing
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "PYSEC-9", "source": "pysec", "ecosystem": "pypi", "package": "urllib3", "affected": [{"introduced": "2.0.0", "last_affected": "2.5.0"}]}]}
      """
    When I run "pubfleet floors propose advisories.json floors.json"
    Then it prints "left: PYSEC-9 (pypi urllib3) names no fixed version, so it proposes no floor"
    And "floors.json" has 1 floor

  Scenario: PyPI names match as PEP 503 normalises them
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "PYSEC-1", "source": "pysec", "ecosystem": "pypi", "package": "Jinja2", "affected": [{"fixed": "3.1.5"}]}, {"id": "PYSEC-2", "source": "pysec", "ecosystem": "pypi", "package": "jinja2", "affected": [{"fixed": "3.1.6"}]}]}
      """
    When I run "pubfleet floors propose advisories.json floors.json"
    Then it prints "raised: pypi jinja2 from 3.1.5 to 3.1.6 (PYSEC-2)"
    And "floors.json" has 2 floors

  Scenario: An advisory pubrules could not read as a floor is left, and the others go in
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GO-1", "source": "ghsa-reviewed", "ecosystem": "go", "package": "x", "affected": [{"fixed": "1.0.0"}]}, {"id": "RUSTSEC-1", "source": "rustsec", "ecosystem": "crates", "package": "serde_json", "affected": [{"fixed": "1.0.157"}]}]}
      """
    When I run "pubfleet floors propose advisories.json floors.json"
    Then it succeeds
    And it prints "left: GO-1 (go x) can't be a floor: ecosystem must be one of crates, npm, pypi"
    And "floors.json" has 2 floors

  Scenario: An advisories file of the wrong shape is refused
    Given a file "advisories.json" holding "{"advisories": [{"id": "X"}]}"
    When I run "pubfleet floors propose advisories.json floors.json"
    Then it fails
    And stderr mentions "must hold"

  Scenario Outline: Each trusted source may propose a floor
    Given a file "advisories.json" holding "{"advisories": [{"id": "<id>", "source": "<source>", "ecosystem": "<ecosystem>", "package": "pkg", "affected": [{"fixed": "2.0.0"}]}]}"
    When I run "pubfleet floors propose advisories.json --today 2026-12-18 floors.json"
    Then it succeeds
    And it prints "added: <ecosystem> pkg from 2.0.0 (<id>)"
    And the floor of "pkg" in "floors.json" came from "<source>"

    Examples:
      | id                  | source        | ecosystem |
      | GHSA-aaaa-bbbb-cccc | ghsa-reviewed | npm       |
      | RUSTSEC-2026-0001   | rustsec       | crates    |
      | PYSEC-2026-1        | pysec         | pypi      |

  Scenario Outline: An advisory of another source, or of none, is refused with the whole file
    Given a file "advisories.json" holding "{"advisories": [{"id": "RUSTSEC-1", "source": "rustsec", "ecosystem": "crates", "package": "serde_json", "affected": [{"fixed": "1.0.157"}]}, {"id": "X-1",<source> "ecosystem": "npm", "package": "pkg", "affected": [{"fixed": "2.0.0"}]}]}"
    When I run "pubfleet floors propose advisories.json floors.json"
    Then it fails
    And stderr mentions "only advisories from ghsa-reviewed, rustsec, pysec may propose a floor, not X-1 (<named>)"
    And "floors.json" has 1 floor

    Examples:
      | source              | named     |
      | "source": "other",  | other     |
      |                     | no source |

  # --- Expiring -------------------------------------------------------------------------

  Scenario: A floor no repository is below has expired
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{}"
    And a file "two/tests/requirements.lock" holding "urllib3==2.6.0"
    When I run "pubfleet floors prune --check --checkout one --checkout two floors.json"
    Then the exit code is 1
    And it prints "expired: npm minimatch 11.0.10 (GHSA-minimatch)"
    And "floors.json" has 1 floor

  Scenario: Without --check the expired floors are removed
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{}"
    When I run "pubfleet floors prune --checkout one floors.json"
    Then it prints "expired: npm minimatch 11.0.10 (GHSA-minimatch)"
    And "floors.json" has 0 floors

  Scenario: A floor one repository is still below stays
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{}"
    And a file "two/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/glob/node_modules/minimatch": {"version": "10.2.0"}}}"
    And a file "two/package.json" holding "{}"
    When I run "pubfleet floors prune --checkout one --checkout two floors.json"
    Then stdout is empty
    And "floors.json" has 1 floor

  Scenario: A copy of an older major outside every affected range does not keep a floor
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}, "node_modules/glob/node_modules/minimatch": {"version": "3.1.2"}}}"
    And a file "one/package.json" holding "{}"
    When I run "pubfleet floors prune --check --checkout one floors.json"
    Then it prints "expired: npm minimatch 11.0.10 (GHSA-minimatch)"

  Scenario: A floor its own override still holds up stays
    # The copies are past the floor only because `pubrules floors apply` overrides them;
    # without the floor, apply drops the override and npm can put them back in the range.
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{"overrides": {"js-yaml": "4.3.2", "minimatch@>=10.0.0 <11.0.10": ">=11.0.10 <12.0.0"}}"
    When I run "pubfleet floors prune --checkout one floors.json"
    Then it prints "held: npm minimatch 11.0.10: no locked copy is below it, but its override in one holds them up; it stays"
    And it does not print "expired:"
    And "floors.json" has 1 floor

  Scenario: An override of another package, or a person's plain pin, holds no floor up
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{"overrides": {"minimatch": "11.0.12", "semver@>=7.0.0 <7.8.6": ">=7.8.6 <8.0.0"}}"
    And a file "one/node_modules/x/package.json" holding "{"overrides": {"minimatch@>=10.0.0 <11.0.10": ">=11.0.10 <12.0.0"}}"
    When I run "pubfleet floors prune --checkout one floors.json"
    Then it prints "expired: npm minimatch 11.0.10 (GHSA-minimatch)"
    And it does not print "held:"
    And "floors.json" has 0 floors

  Scenario: Pruning needs the repositories
    When I run "pubfleet floors prune --check floors.json"
    Then it fails
    And stderr mentions "the following arguments are required: --checkout"

  Scenario Outline: A repository handed in with no locked copy fails, and nothing is removed
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{}"
    And a file "two/README.md" holding "a checkout that left its locks out"
    When I run "pubfleet floors prune <check> --checkout one --checkout two floors.json"
    Then it fails
    And it prints "no locks: two has no locked copy, so it would count as past every floor"
    And stderr mentions "removing nothing: two handed in with no locked copy; check its checkout"
    And "floors.json" has 1 floor

    Examples:
      | check   |
      | --check |
      |         |

  Scenario: Asking OSV about a repository handed in with no locked copy fails
    Given a file "one/README.md" holding "a checkout that left its locks out"
    When I run "pubfleet floors advisories --output found.json --checkout one floors.json"
    Then it fails
    And stderr mentions "one was handed in with no locked copy; check its checkout"

  # --- Asking OSV ---------------------------------------------------------------------------
  # OSV's answers here are a hand-written integrations cassette, from OSV's documented
  # API (api.osv.dev is not reachable from where they were written). A laptop recording
  # of the same exchange (minimatch 11.0.8, GHSA-3924-r96c-gp9w) makes them real.

  Scenario: Advisories OSV knows for the locked copies are sorted into proposals and alerts
    # Three answers for three versions: minimatch 11.0.8, locked twice, is asked about once
    # (the client refuses a batch answer of another length).
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.8"}, "node_modules/a/node_modules/minimatch": {"version": "11.0.8"}, "node_modules/semver": {"version": "7.8.5"}}}"
    And a file "one/package.json" holding "{}"
    And a file "two/tests/requirements.lock" holding "urllib3==2.5.0"
    And OSV answers the batch with:
      """
      {"results": [{"vulns": [{"id": "GHSA-3924-r96c-gp9w"}, {"id": "GHSA-gone-gone-gone"}]}, {"vulns": [{"id": "GHSA-rfgr-cjwv-66j6"}, {"id": "OSV-2026-1"}]}, {"vulns": [{"id": "PYSEC-2026-9"}]}]}
      """
    And OSV's record for "GHSA-3924-r96c-gp9w" is:
      """
      {"id": "GHSA-3924-r96c-gp9w", "aliases": ["CVE-2026-141514"], "database_specific": {"github_reviewed": true},
       "affected": [{"package": {"ecosystem": "npm", "name": "minimatch"}, "ranges": [{"type": "SEMVER", "events": [{"introduced": "11.0.6"}, {"fixed": "11.0.10"}]}]}]}
      """
    And OSV's record for "GHSA-gone-gone-gone" is:
      """
      {"id": "GHSA-gone-gone-gone", "withdrawn": "2026-12-12T08:00:00Z", "database_specific": {"github_reviewed": true},
       "affected": [{"package": {"ecosystem": "npm", "name": "minimatch"}, "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, {"fixed": "11.0.9"}]}]}]}
      """
    And OSV's record for "GHSA-rfgr-cjwv-66j6" is:
      """
      {"id": "GHSA-rfgr-cjwv-66j6", "database_specific": {"github_reviewed": true},
       "affected": [{"package": {"ecosystem": "npm", "name": "semver"}, "ranges": [{"type": "SEMVER", "events": [{"introduced": "7.0.0"}, {"last_affected": "7.8.5"}]}]}]}
      """
    And OSV's record for "OSV-2026-1" is:
      """
      {"id": "OSV-2026-1", "affected": [{"package": {"ecosystem": "npm", "name": "semver"}, "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, {"fixed": "7.8.6"}]}]}]}
      """
    And OSV's record for "PYSEC-2026-9" is:
      """
      {"id": "PYSEC-2026-9", "affected": [{"package": {"ecosystem": "PyPI", "name": "urllib3"}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "2.0.0"}, {"fixed": "2.6.0"}]}]}]}
      """
    And OSV's record for "GHSA-minimatch" is:
      """
      {"id": "GHSA-minimatch", "affected": []}
      """
    When I run "pubfleet floors advisories --output found.json --checkout one --checkout two floors.json"
    Then it succeeds
    And it prints "withdrawn: GHSA-gone-gone-gone (npm minimatch, ghsa-reviewed) was withdrawn at 2026-12-12T08:00:00Z, so it proposes no floor"
    And it prints "alert: GHSA-rfgr-cjwv-66j6 (npm semver, ghsa-reviewed) names no fixed version, so it proposes no floor"
    And it prints "alert: OSV-2026-1 (npm semver, other): its source may not propose a floor"
    And it prints "proposing: 2 advisories in found.json"
    And "found.json" proposes "GHSA-3924-r96c-gp9w, PYSEC-2026-9"

  Scenario: What it writes is what `propose` takes
    Given a file "one/tests/requirements.lock" holding "urllib3==2.5.0"
    And OSV answers the batch with:
      """
      {"results": [{"vulns": [{"id": "PYSEC-2026-9"}]}]}
      """
    And OSV's record for "PYSEC-2026-9" is:
      """
      {"id": "PYSEC-2026-9", "affected": [{"package": {"ecosystem": "PyPI", "name": "urllib3"}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "2.0.0"}, {"fixed": "2.6.0"}]}]}]}
      """
    And OSV's record for "GHSA-minimatch" is:
      """
      {"id": "GHSA-minimatch", "affected": []}
      """
    When I run "pubfleet floors advisories --output found.json --checkout one floors.json"
    And I run "pubfleet floors propose found.json --today 2026-12-18 floors.json"
    Then it succeeds
    And it prints "added: pypi urllib3 from 2.6.0 (PYSEC-2026-9)"
    And the floor of "urllib3" in "floors.json" came from "pysec"

  Scenario Outline: With --ready, an advisory waits until its fix is 6 hours old
    Given a file "one/tests/requirements.lock" holding "urllib3==2.5.0"
    And OSV answers the batch with:
      """
      {"results": [{"vulns": [{"id": "PYSEC-2026-9"}]}]}
      """
    And OSV's record for "PYSEC-2026-9" is:
      """
      {"id": "PYSEC-2026-9", "affected": [{"package": {"ecosystem": "PyPI", "name": "urllib3"}, "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "2.0.0"}, {"fixed": "2.6.0"}]}]}]}
      """
    And OSV's record for "GHSA-minimatch" is:
      """
      {"id": "GHSA-minimatch", "affected": []}
      """
    And PyPI published "urllib3" 2.6.0 at "2026-12-27T08:00:00Z"
    And it is "<now>"
    When I run "pubfleet floors advisories --output found.json --ready --checkout one floors.json"
    Then it succeeds
    And it prints "<says>"

    Examples:
      | now                  | says                                                                                                                        |
      | 2026-12-27T13:59:00Z | waits: PYSEC-2026-9 (pypi urllib3, pysec): its fix is too new to take: urllib3 2.6.0, until 2026-12-27 14:00 UTC |
      | 2026-12-27T14:01:00Z | proposing: 1 advisories in found.json                                                                                       |

  Scenario: An advisory a floor names that OSV withdrew is told, to take out by hand
    Given a file "one/tests/requirements.lock" holding "urllib3==2.6.0"
    And OSV answers the batch with:
      """
      {"results": [{}]}
      """
    And OSV's record for "GHSA-minimatch" is:
      """
      {"id": "GHSA-minimatch", "withdrawn": "2026-12-12T08:00:00Z", "affected": []}
      """
    When I run "pubfleet floors advisories --output found.json --checkout one floors.json"
    Then it succeeds
    And it prints "withdrawn floor: npm minimatch 11.0.10 names GHSA-minimatch, withdrawn at 2026-12-12T08:00:00Z: take it out of the floor by hand"
    And "floors.json" has 1 floor

  Scenario: An advisory a floor names that OSV no longer answers for is an alert, not a failure
    Given a file "one/tests/requirements.lock" holding "urllib3==2.6.0"
    And OSV answers the batch with:
      """
      {"results": [{}]}
      """
    And OSV has no record for "GHSA-minimatch"
    When I run "pubfleet floors advisories --output found.json --checkout one floors.json"
    Then it succeeds
    And it prints "unchecked: GHSA-minimatch (npm minimatch): OSV did not answer for it"

  Scenario: OSV not answering the batch fails, and writes nothing
    Given a file "one/tests/requirements.lock" holding "urllib3==2.6.0"
    And OSV does not answer the batch
    When I run "pubfleet floors advisories --output found.json --checkout one floors.json"
    Then it fails
    And stderr mentions "OSV could not be asked about 1 locked versions"
    And the file "found.json" does not exist

  Scenario: Asking OSV needs the repositories
    When I run "pubfleet floors advisories --output found.json floors.json"
    Then it fails
    And stderr mentions "the following arguments are required: --checkout"

  Scenario: A withdrawn time that is not a timestamp is not printed
    Given a file "one/tests/requirements.lock" holding "urllib3==2.6.0"
    And OSV answers the batch with:
      """
      {"results": [{}]}
      """
    And OSV's record for "GHSA-minimatch" is:
      """
      {"id": "GHSA-minimatch", "withdrawn": "see https://example.com/please-click", "affected": []}
      """
    When I run "pubfleet floors advisories --output found.json --checkout one floors.json"
    Then it succeeds
    And it prints "withdrawn floor: npm minimatch 11.0.10 names GHSA-minimatch, withdrawn at an unreadable time"
    And it does not print "example.com"
