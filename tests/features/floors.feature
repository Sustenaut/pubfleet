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
    When I run "pubfleet floors --check floors.json"
    Then it succeeds

  Scenario: A file pubrules would refuse fails the check
    Given a file "bad.json" holding "{"version": 1, "floors": [{"ecosystem": "go", "package": "x", "min": "1.0.0", "added": "2026-12-15", "advisories": [{"id": "A", "affected": [{"fixed": "1.0.0"}]}]}]}"
    When I run "pubfleet floors --check bad.json"
    Then it fails
    And stderr mentions "floor 1: ecosystem must be one of crates, npm, pypi"

  Scenario: A file that is not JSON fails the check
    Given a file "bad.json" holding "{"
    When I run "pubfleet floors --check bad.json"
    Then it fails
    And stderr mentions "bad.json can't be read as JSON"

  Scenario: A floor lower than the base branch's fails the check
    Given "floors.json" is kept as "base.json"
    And the floor of "minimatch" in "floors.json" is "11.0.5", fixed there
    When I run "pubfleet floors --check --base base.json floors.json"
    Then it fails
    And stderr mentions "npm minimatch: the floor went down, from 11.0.10 to 11.0.5; a floor only rises"

  Scenario: A raised or removed floor passes against the base branch's
    Given "floors.json" is kept as "base.json"
    And the floor of "minimatch" in "floors.json" is "11.0.12"
    When I run "pubfleet floors --check --base base.json floors.json"
    Then it succeeds

  # --- Proposing ------------------------------------------------------------------------

  Scenario: An advisory for a package with no floor adds one at its highest fix
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "RUSTSEC-1", "ecosystem": "crates", "package": "serde_json", "affected": [{"introduced": "0", "fixed": "1.0.150"}, {"introduced": "1.0.152", "fixed": "1.0.157"}]}]}
      """
    When I run "pubfleet floors --propose advisories.json --today 2026-12-15 floors.json"
    Then it succeeds
    And it prints "added: crates serde_json from 1.0.157 (RUSTSEC-1)"
    And the floor of "serde_json" in "floors.json" was added "2026-12-15" from "1.0.157"
    And "floors.json" is a sound floors file

  Scenario: An advisory with a higher fix joins a floor and raises it
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GHSA-2", "ecosystem": "npm", "package": "minimatch", "affected": [{"introduced": "11.0.0", "fixed": "11.0.14"}]}]}
      """
    When I run "pubfleet floors --propose advisories.json floors.json"
    Then it prints "raised: npm minimatch from 11.0.10 to 11.0.14 (GHSA-2)"
    And the floor of "minimatch" in "floors.json" names "GHSA-minimatch, GHSA-2"

  Scenario: An advisory with a lower fix joins a floor and leaves it where it is
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GHSA-3", "ecosystem": "npm", "package": "minimatch", "affected": [{"fixed": "9.0.6"}]}]}
      """
    When I run "pubfleet floors --propose advisories.json floors.json"
    Then it prints "joined: npm minimatch at 11.0.10 (GHSA-3)"
    And the floor of "minimatch" in "floors.json" is "11.0.10"

  Scenario: An advisory already in the file changes nothing
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GHSA-minimatch", "ecosystem": "npm", "package": "minimatch", "affected": [{"introduced": "10.0.0", "fixed": "11.0.10"}]}]}
      """
    When I run "pubfleet floors --propose advisories.json floors.json"
    Then stdout is empty
    And the floor of "minimatch" in "floors.json" names "GHSA-minimatch"

  Scenario: An advisory a floor already names by an alias joins it once, with its source
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "RUSTSEC-7", "aliases": ["GHSA-7"], "source": "rustsec", "ecosystem": "crates", "package": "time", "affected": [{"fixed": "0.3.47"}]}, {"id": "GHSA-7", "aliases": ["RUSTSEC-7"], "source": "ghsa-reviewed", "ecosystem": "crates", "package": "time", "affected": [{"fixed": "0.3.47"}]}]}
      """
    When I run "pubfleet floors --propose advisories.json floors.json"
    Then it prints "added: crates time from 0.3.47 (RUSTSEC-7)"
    And it does not print "GHSA-7"
    And the floor of "time" in "floors.json" names "RUSTSEC-7"
    And the floor of "time" in "floors.json" came from "rustsec"

  Scenario: An advisory with no fixed version proposes nothing
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "PYSEC-9", "ecosystem": "pypi", "package": "urllib3", "affected": [{"introduced": "2.0.0", "last_affected": "2.5.0"}]}]}
      """
    When I run "pubfleet floors --propose advisories.json floors.json"
    Then it prints "left: PYSEC-9 (pypi urllib3) names no fixed version, so it proposes no floor"
    And "floors.json" has 1 floor

  Scenario: PyPI names match as PEP 503 normalises them
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "PYSEC-1", "ecosystem": "pypi", "package": "Jinja2", "affected": [{"fixed": "3.1.5"}]}, {"id": "PYSEC-2", "ecosystem": "pypi", "package": "jinja2", "affected": [{"fixed": "3.1.6"}]}]}
      """
    When I run "pubfleet floors --propose advisories.json floors.json"
    Then it prints "raised: pypi jinja2 from 3.1.5 to 3.1.6 (PYSEC-2)"
    And "floors.json" has 2 floors

  Scenario: An advisory pubrules could not read as a floor is left, and the others go in
    Given a file "advisories.json" holding:
      """
      {"advisories": [{"id": "GO-1", "ecosystem": "go", "package": "x", "affected": [{"fixed": "1.0.0"}]}, {"id": "RUSTSEC-1", "ecosystem": "crates", "package": "serde_json", "affected": [{"fixed": "1.0.157"}]}]}
      """
    When I run "pubfleet floors --propose advisories.json floors.json"
    Then it succeeds
    And it prints "left: GO-1 (go x) can't be a floor: ecosystem must be one of crates, npm, pypi"
    And "floors.json" has 2 floors

  Scenario: An advisories file of the wrong shape is refused
    Given a file "advisories.json" holding "{"advisories": [{"id": "X"}]}"
    When I run "pubfleet floors --propose advisories.json floors.json"
    Then it fails
    And stderr mentions "must hold"

  # --- Expiring -------------------------------------------------------------------------

  Scenario: A floor no repository is below has expired
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{}"
    And a file "two/tests/requirements.lock" holding "urllib3==2.6.0"
    When I run "pubfleet floors --expired --repos one two -- floors.json"
    Then it prints "expired: npm minimatch 11.0.10 (GHSA-minimatch)"
    And "floors.json" has 1 floor

  Scenario: --write removes the expired floors
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{}"
    When I run "pubfleet floors --expired --write --repos one -- floors.json"
    Then it prints "expired: npm minimatch 11.0.10 (GHSA-minimatch)"
    And "floors.json" has 0 floors

  Scenario: A floor one repository is still below stays
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}}}"
    And a file "one/package.json" holding "{}"
    And a file "two/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/glob/node_modules/minimatch": {"version": "10.2.0"}}}"
    And a file "two/package.json" holding "{}"
    When I run "pubfleet floors --expired --write --repos one two -- floors.json"
    Then stdout is empty
    And "floors.json" has 1 floor

  Scenario: A copy of an older major outside every affected range does not keep a floor
    Given a file "one/package-lock.json" holding "{"lockfileVersion": 3, "packages": {"": {}, "node_modules/minimatch": {"version": "11.0.12"}, "node_modules/glob/node_modules/minimatch": {"version": "3.1.2"}}}"
    And a file "one/package.json" holding "{}"
    When I run "pubfleet floors --expired --repos one -- floors.json"
    Then it prints "expired: npm minimatch 11.0.10 (GHSA-minimatch)"

  Scenario: --expired needs the repositories
    When I run "pubfleet floors --expired floors.json"
    Then it fails
    And stderr mentions "--expired takes --repos"
