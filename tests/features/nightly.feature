Feature: The nightly keeps every governed repository current, through a pull request
  nightly.yml checks out each repository the repos input governs and runs
  `pubrules nightly` there (.github/nightly/update.sh), which commits the moved
  pins and the updates and writes the pull request's body. The workflow keeps
  one pull request per repository and never merges it itself: a green one goes into
  main's merge queue, pinned to the commit CI passed, labelled for its release where
  the repository releases by label, so a person's only step is to approve that
  release. It installs pubrules'
  latest release when its api is the one pubfleet was tested on, else the one the
  latest pubfleet release locks (.github/nightly/install.sh), so each repository
  moves to that pubrules.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Scenario: The nightly workflow updates one pull request and merges none itself
    When I parse the workflow "nightly.yml"
    Then it runs by hand and when called, with no schedule of its own
    And neither it nor its script merges a pull request, or turns on auto-merge
    And its script updates an open pull request before opening one
    And its script re-tests the pins alone when CI fails

  Scenario: The nightly pushes as its GitHub App, one repository at a time
    When I parse the workflow "nightly.yml"
    Then each repository's token comes from the Sustenaut nightly app, for that repository alone
    And the token may write only contents, pull requests and workflows, and read actions
    And without the app it falls back to PUBRULES_BUMP_TOKEN with a warning

  Scenario: A control plane calls the nightly with a repos input and neutral secrets
    When I parse the workflow "nightly.yml"
    Then it can be called with the input "repos" and the secrets "client-id, app-key, notify-token, notify-user"
    And run by hand it takes the same repos input
    And a repository it can't read for the report doesn't stop the others
    And only what the repos input governs gets a pull request
    And it takes pubfleet's script and wheel from the same latest release, whichever repository calls it
    And the pubrules it installs is install.sh's choice, unless the pubrules input names one

  Scenario: The nightly takes pubrel's latest release when crates.io has it
    Given a fake "crates" service
    And the "crates" service answers "GET /crates/pubrel/0.6.2" with 200 and:
      """
      {"version": {"num": "0.6.2", "yanked": false}}
      """
    When I ask which pubrel to use for the release "v0.6.2"
    Then it succeeds
    And it prints:
      """
      0.6.2
      """
    And stderr is empty
    And the "crates" service was asked "GET /crates/pubrel/0.6.2" with the header "User-Agent" set to "pubfleet-nightly (https://github.com/Sustenaut/pubfleet)"

  Scenario: A release not yet on crates.io gives way to the newest that is, with a warning
    Given a fake "crates" service
    And the "crates" service answers "GET /crates/pubrel/0.6.2" with 404
    And the "crates" service answers "GET /crates/pubrel" with 200 and:
      """
      {"crate": {"max_stable_version": "0.6.1"}}
      """
    When I ask which pubrel to use for the release "v0.6.2"
    Then it succeeds
    And it prints:
      """
      0.6.1
      """
    And stderr mentions "::warning::"
    And stderr mentions "pubrel 0.6.2 is tagged but not on crates.io"
    And the "crates" service was asked "GET /crates/pubrel/0.6.2" with the header "User-Agent" set to "pubfleet-nightly (https://github.com/Sustenaut/pubfleet)"
    And the "crates" service was asked "GET /crates/pubrel" with the header "User-Agent" set to "pubfleet-nightly (https://github.com/Sustenaut/pubfleet)"

  Scenario: A yanked release gives way too
    Given a fake "crates" service
    And the "crates" service answers "GET /crates/pubrel/0.6.2" with 200 and:
      """
      {"version": {"num": "0.6.2", "yanked": true}}
      """
    And the "crates" service answers "GET /crates/pubrel" with 200 and:
      """
      {"crate": {"max_stable_version": "0.6.1"}}
      """
    When I ask which pubrel to use for the release "v0.6.2"
    Then it succeeds
    And it prints:
      """
      0.6.1
      """
    And stderr mentions "::warning::"
    And stderr mentions "not on crates.io"

  Scenario: Without crates.io it tries the latest release, saying so
    Given a fake "crates" service
    And the "crates" service answers "GET /crates/pubrel/0.6.2" with 503
    And the "crates" service answers "GET /crates/pubrel" with 503
    When I ask which pubrel to use for the release "v0.6.2"
    Then it succeeds
    And it prints:
      """
      0.6.2
      """
    And stderr mentions "::warning::"
    And stderr mentions "crates.io didn't answer"

  Scenario: The nightly asks crates.io before installing pubrel
    When I parse the workflow "nightly.yml"
    Then it chooses pubrel with pubrel-version.sh, and installs that version

  Scenario: The nightly installs pubrules' latest release when its api is the one pubfleet was tested on
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And a stand-in "gh" that answers in turn:
      | args                                                                  | stdout       |
      | release view --repo Sustenaut/pubrules --json tagName --jq .tagName   | v0.51.0      |
      | release view v0.51.0 --repo Sustenaut/pubrules --json assets --jq *   | sha256:abc12 |
      | release download v0.51.0 --repo Sustenaut/pubrules --pattern pubrules-0.51.0-py3-none-any.whl --dir * |  |
    And a stand-in "sha256sum" that prints "abc12  pubrules-0.51.0-py3-none-any.whl"
    And the environment does not set "PUBRULES_TAG"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      -m pip install --quiet --no-deps */pubrules-0.51.0-py3-none-any.whl
      """
    And "pubfleet" was run with "pubrules-api --check"
    And it does not print "::warning::"

  Scenario: A latest pubrules whose api changed goes back to the one pubfleet's lock pins, with a warning
    Given a stand-in "python"
    And a stand-in "pubfleet" that answers in turn:
      | args                 | exit | stderr                                       |
      | pubrules-api --check | 1    | confined: tested on one shape, installed is another |
      | --version            | 0    |                                              |
    And a stand-in "pubrules"
    And a stand-in "gh" that answers in turn:
      | args                                                                  | stdout       |
      | release view --repo Sustenaut/pubrules --json tagName --jq .tagName   | v0.51.0      |
      | release view v0.51.0 --repo Sustenaut/pubrules --json assets --jq *   | sha256:abc12 |
      | release download *                                                     |              |
    And a stand-in "sha256sum" that prints "abc12  pubrules-0.51.0-py3-none-any.whl"
    And the environment does not set "PUBRULES_TAG"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      -m pip install --quiet --no-deps */pubrules-0.51.0-py3-none-any.whl
      -m pip install --quiet --force-reinstall --no-deps --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      """
    And it prints "::warning::pubrules v0.51.0 changed what pubfleet imports from pubrules.api"

  Scenario: A latest pubrules wheel whose sha256 differs from GitHub's is not installed
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And a stand-in "gh" that answers in turn:
      | args                                                                  | stdout       |
      | release view --repo Sustenaut/pubrules --json tagName --jq .tagName   | v0.51.0      |
      | release view v0.51.0 --repo Sustenaut/pubrules --json assets --jq *   | sha256:abc12 |
      | release download *                                                     |              |
    And a stand-in "sha256sum" that prints "ffff0  pubrules-0.51.0-py3-none-any.whl"
    And the environment does not set "PUBRULES_TAG"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      """
    And it prints "could not be read and checked against its sha256"

  Scenario: When GitHub doesn't say which pubrules is latest, the nightly stays on the lock's
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And a stand-in "gh" that fails, saying "HTTP 502"
    And the environment does not set "PUBRULES_TAG"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      """
    And it prints "staying on the pubrules pubfleet v0.1.0 is tested with"

  Scenario: The pubrules input moves the repositories to that pubrules instead, with a warning
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And the environment sets "PUBRULES_TAG" to "v0.33.1"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it succeeds
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubrules/releases/download/v0.33.1/pubrules-0.33.1-py3-none-any.whl
      """
    And it prints "::warning::"
    And it prints "governed repositories move to pubrules v0.33.1"

  Scenario: A pubrules input that is not a release tag is refused
    Given a stand-in "python"
    And a stand-in "pubfleet"
    And a stand-in "pubrules"
    And the environment sets "PUBRULES_TAG" to "main"
    And a file ".github/nightly/install.sh" copied from ".github/nightly/install.sh"
    And the file ".github/nightly/install.sh" is executable
    When I run ".github/nightly/install.sh v0.1.0"
    Then it fails
    And stderr mentions "must be a release tag"
    And "python" was run, in turn, with arguments matching:
      """
      -m pip install --quiet --only-binary :all: --require-hashes -r */scratch/tests/requirements.lock
      -m pip install --quiet --no-deps https://github.com/Sustenaut/pubfleet/releases/download/v0.1.0/pubfleet-0.1.0-py3-none-any.whl
      """

  Scenario: The nightly never moves a repository to an older pubrules
    Given a file "pubrules" holding:
      """
      #!/usr/bin/env bash
      # Managed by pubrules 0.35.0: `pubrules sync` rewrites this file
      """
    And a stand-in "pubrules" that prints "pubrules 0.33.0"
    And a file "not-backwards.sh" copied from ".github/nightly/not-backwards.sh"
    And the file "not-backwards.sh" is executable
    When I run "./not-backwards.sh"
    Then the exit code is 1
    And it prints:
      """
      it runs pubrules 0.35.0, newer than tonight's 0.33.0: not moved back
      """

  Scenario Outline: The same or a newer pubrules goes on
    Given a file "pubrules" holding:
      """
      #!/usr/bin/env bash
      # Managed by pubrules <pinned>: `pubrules sync` rewrites this file
      """
    And a stand-in "pubrules" that prints "pubrules <installed>"
    And a file "not-backwards.sh" copied from ".github/nightly/not-backwards.sh"
    And the file "not-backwards.sh" is executable
    When I run "./not-backwards.sh"
    Then it succeeds

    Examples:
      | pinned | installed |
      | 0.33.0 | 0.36.0    |
      | 0.36.0 | 0.36.0    |
      | 0.9.9  | 0.10.0    |

  Scenario: A repository that pins no pubrules goes on
    Given a stand-in "pubrules" that prints "pubrules 0.33.0"
    And a file "not-backwards.sh" copied from ".github/nightly/not-backwards.sh"
    And the file "not-backwards.sh" is executable
    When I run "./not-backwards.sh"
    Then it succeeds

  Scenario: The update script checks before it moves anything
    When I read the nightly's update script
    Then it runs not-backwards.sh before pubrules nightly

  Scenario: The nightly checks every repository it is given for dependency cycles, apart from the updates
    When I parse the workflow "nightly.yml"
    Then its cycles job runs pubfleet cycles on the repos input
    And the cycles job reads with the nightly app's token for the owner, contents read only
    And the update job does not wait for the cycles job

  # --- The security pass ---------------------------------------------------------------

  Scenario: The security pass raises the copies below a floor in one pull request, and lists what it left
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And pubrules floors apply leaves a copy, reporting "left: serde_json 1.0.157: needs a cargo vet audit"
    When the security pass runs
    Then it opens the pull request "Security: advisory floors" from the branch "pubrules-security"
    And the branch "pubrules-security" carries one commit on main, "Advisory floors"
    And its body lists "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)" under "Raised"
    And its body lists "serde_json 1.0.157: needs a cargo vet audit" under "Left, for a person"
    And the DM says "advisory floors <https://github.com/o/r/pull/7|#7> are green"
    And the DM does not say "nights"

  Scenario: The floors commit carries a security change row for the package pubrel releases
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    When the security pass runs
    Then the branch "pubrules-security" carries one commit on main, "Advisory floors"
    And that commit carries a "security" change row saying "Raise locked dependencies to the fleet's advisory floors"

  Scenario: A change row that can't be recorded withholds no floor, and the body says so
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And pubrules record fails, saying "no pubrel.toml"
    When the security pass runs
    Then it opens the pull request "Security: advisory floors" from the branch "pubrules-security"
    And the branch "pubrules-security" carries one commit on main, "Advisory floors"
    And its body lists "change row not recorded: pubrel check: no pubrel.toml" under "Left, for a person"

  Scenario: A night with the same floors and a new change row still leaves the open pull request alone
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    And last night's security pass opened #7 with the same floors
    When the security pass runs
    Then it neither pushes, edits nor DMs, and says #7 already carries tonight's floors

  Scenario: From its third night open, the DM says the bumps wait on it
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the security pull request #5 has been open for 3 nights
    When the security pass runs
    Then it edits #5 instead of opening another
    And the DM says "Open for 3 nights: o/r's bumps wait on it."

  Scenario: On its second night open, the DM does not escalate
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the security pull request #5 has been open for 2 nights
    When the security pass runs
    Then it edits #5 instead of opening another
    And the DM does not say "nights"

  Scenario: A night that brings the same floors leaves the open pull request, its CI and the DM alone
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And last night's security pass opened #7 with the same floors
    When the security pass runs
    Then it neither pushes, edits nor DMs, and says #7 already carries tonight's floors

  Scenario: When nothing is below a floor, the open security pull request is closed
    Given the security pull request #5 has been open for 1 nights
    When the security pass runs
    Then it closes #5, saying main is at or above every floor

  Scenario: Without a floors file there is no security pass
    Given no floors file is handed in
    When the security pass runs
    Then it asks GitHub nothing and says so in the summary

  Scenario: The bumps wait for the floors, and the workflow runs both passes
    When I parse the workflow "nightly.yml"
    Then the update script waits while the security pull request is open
    And the update job runs the security pass before the update script, both whatever the other does
    And the floors input is checked by pubfleet floors before the pass reads it

  # --- Passes: one run, or each on its own schedule --------------------------------------

  Scenario Outline: The passes input picks which passes a run makes
    When the update job runs with the passes "<passes>"
    Then it ran "<ran>"

    Examples:
      | passes   | ran                 |
      | all      | security.sh update.sh |
      | security | security.sh         |
      | updates  | update.sh           |

  Scenario: Both passes run, and the run fails, when the first fails
    Given the security pass fails
    When the update job runs with the passes "all"
    Then it ran "security.sh update.sh"
    And it failed

  Scenario Outline: The passes are checked before any repository is touched
    When the passes check runs with the passes "<passes>" and floors "<floors>"
    Then the check <outcome>

    Examples:
      | passes   | floors | outcome                                              |
      | all      |        | passes                                               |
      | updates  |        | passes                                               |
      | security | {}     | passes                                               |
      | security |        | fails saying "passes security needs the floors input" |
      | nightly  | {}     | fails saying "passes must be all, security or updates" |

  Scenario: Run by hand or called, the passes default to all, and cycles skip a security run
    When I parse the workflow "nightly.yml"
    Then the input "passes" defaults to "all" by hand and when called
    And the cycles job is skipped when the passes are "security"


  # --- The floors on top of the bumps ------------------------------------------------

  Scenario: The bumps carry the floors on top, so a repository on an old pubrules gets both in one pull request
    Given pubrules nightly makes the commits "pins"
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    And CI fails below the floor
    When the update script runs
    Then the branch "pubrules-nightly" carries the commits "pins, Advisory floors" on main
    And the floors commit carries a "security" change row
    And the nightly pull request's body lists "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)" under "Advisory floors"
    And the DM says "is green (pins floors)"

  Scenario: When the dependency updates fail CI, the pins go alone with the floors
    Given pubrules nightly makes the commits "pins deps"
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And CI fails with the dependency updates
    And CI fails below the floor
    When the update script runs
    Then the branch "pubrules-nightly" carries the commits "pins, Advisory floors" on main
    And the DM says "is green with the pub* pins alone"
    And the edited body lists "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)" under "Advisory floors" once

  Scenario: A night with nothing to update applies no floors
    Given pubrules nightly has nothing to update
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    When the update script runs
    Then no floors are applied and no pull request is made

  # --- A green pull request is handed on: queued, and labelled for its release ----------

  Scenario: A green nightly pull request is queued, pinned to the commit CI passed
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And no pull request is labelled
    And the DM says "is green (pins), queued to merge."

  Scenario: Where the repository releases its package by label, the pull request is labelled for that release
    Given pubrules nightly makes the commits "pins"
    And pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    And the repository releases "pubrel" by label
    And CI fails below the floor
    When the update script runs
    Then the pull request #7 is labelled "release-pubrel"
    And the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And the DM says "labelled release-pubrel, queued to merge: approve its release when asked."

  Scenario: A pull request that carries no change row gets no release label
    Given pubrules nightly makes the commits "pins"
    And the repository releases "pubrel" by label
    When the update script runs
    Then no pull request is labelled
    And the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"

  Scenario: A repository that releases no package, such as a service, has its pull request left for a person
    Given pubrules nightly makes the commits "pins"
    When the update script runs
    Then no pull request is queued
    And no pull request is labelled
    And the DM says "this repository releases no package: merge it when you are ready."

  Scenario: A repository that releases a package but deploys on merge has its pull request left for a person
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package and deploys on merge
    When the update script runs
    Then no pull request is queued
    And the DM says "this repository deploys on merge: merge it when you are ready."

  Scenario: A deploying repository the state marks to queue has its pull request queued
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package and deploys on merge
    And the state marks the repository to queue
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And the DM says "is green (pins), queued to merge."

  Scenario: Where main has no merge queue, the pull request is left for a person
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And main has no merge queue
    When the update script runs
    Then no pull request is queued
    And the DM says "main has no merge queue: merge it when you are ready."

  Scenario: A queue GitHub refuses leaves the pull request for a person, with a warning
    Given pubrules nightly makes the commits "pins"
    And the repository releases a package
    And GitHub refuses to queue the pull request
    When the update script runs
    Then it succeeds with the warning "o/r: #7 could not be queued"
    And the DM says "not queued (GitHub refused): merge it when you are ready."

  Scenario: The pins that go alone are queued at the pins' commit
    Given pubrules nightly makes the commits "pins deps"
    And the repository releases a package
    And CI fails with the dependency updates
    When the update script runs
    Then the pull request #7 is queued in main's merge queue at the head of "pubrules-nightly"
    And the DM says "is green with the pub* pins alone"

  Scenario: A green security pull request is queued and labelled for its security release
    Given pubrules floors apply raises a copy, reporting "serde_json 1.0.140 -> 1.0.157 in Cargo.lock (RUSTSEC-2026-0649)"
    And the repository releases a package with pubrel
    And the repository releases "pubrel" by label
    When the security pass runs
    Then the pull request #7 is labelled "release-pubrel"
    And the pull request #7 is queued in main's merge queue at the head of "pubrules-security"
    And the DM says "are green, labelled release-pubrel, queued to merge: approve its release when asked."
