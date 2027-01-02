Feature: pubfleet fleet-runs checks the fleet-wide runs a control plane starts on a schedule
  A state repository's fleet-runs.json names each fleet-wide run: the workflow a
  control plane dispatches, the inputs it hands it, its times of day in UTC, the
  files whose change starts it, and how late it may still start. The file below
  has two: the nightly's security pass at 01:41 and whenever floors.json changes,
  and its updates at 02:41.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"
    And a file "fleet-runs.json" holding:
      """
      {"version": 1, "runs": {
        "security": {"workflow": "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml",
                     "inputs": {"passes": "security"}, "at": ["01:41"], "when": {"changed": ["floors.json"]},
                     "late_after_minutes": 240},
        "updates": {"workflow": "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml",
                    "inputs": {"passes": "updates"}, "at": ["02:41"], "late_after_minutes": 360,
                    "branches": ["pubrules-nightly"], "description": "The pubrules-nightly pull requests"}}}
      """

  # --- The file --------------------------------------------------------------------------

  Scenario: A sound file passes, naming its runs
    When I run "pubfleet fleet-runs check fleet-runs.json"
    Then it succeeds
    And it prints:
      """
      fleet-runs.json: 2 runs (security, updates)
      """

  Scenario Outline: A run a control plane couldn't start from fails the check
    Given the run "updates" in "fleet-runs.json" has <key> set to <value>
    When I run "pubfleet fleet-runs check fleet-runs.json"
    Then it fails
    And stderr mentions "run updates: <says>"

    Examples:
      | key                | value                          | says                                                    |
      | workflow           | "release-controlplane/x.yml"   | workflow must be OWNER/REPO/.github/workflows/FILE.yml  |
      | inputs             | {"passes": 1}                  | inputs must be an object of strings                     |
      | at                 | ["2:41"]                       | at: 2:41 is not HH:MM                                   |
      | at                 | ["02:41", "02:41"]             | at names a time twice                                   |
      | days               | ["monday"]                     | days must be a list of mon, tue                         |
      | late_after_minutes | 2                              | late_after_minutes must be a whole number from 5 to 1440 |
      | when               | {"pushed": ["x"]}              | when must be {"changed": [paths in the state repository]} |
      | schedule           | "41 2 * * *"                   | unknown key schedule                                    |
      | ref                | ""                             | ref must be a string                                    |
      | branches           | ["a b"]                        | branches must be a list of branch names                 |
      | asks               | {"package": "anything"}        | asks must be an object of inputs, each with where its values come from: due |
      | asks               | ["package"]                    | asks must be an object of inputs                        |
      | asks               | {"passes": "due"}              | asks and inputs both name passes                        |

  Scenario: Two times closer together than the lateness allowed fail the check
    Given the run "updates" in "fleet-runs.json" has at set to ["02:41", "06:00"]
    When I run "pubfleet fleet-runs check fleet-runs.json"
    Then it fails
    And stderr mentions "run updates: late_after_minutes (360) must be less than the shortest gap between two times (199 minutes)"

  Scenario: A run with neither times nor a trigger fails the check
    Given the run "updates" in "fleet-runs.json" has no at
    When I run "pubfleet fleet-runs check fleet-runs.json"
    Then it fails
    And stderr mentions "run updates: needs at, when or both, or by_hand: nothing would start it"

  Scenario: A run that only a person starts needs neither, and is never due
    Given the run "wave" in "fleet-runs.json" is {"workflow": "Sustenaut/release-controlplane/.github/workflows/release-wave.yml", "by_hand": true}
    When I run "pubfleet fleet-runs check fleet-runs.json"
    Then it succeeds
    And it prints:
      """
      fleet-runs.json: 3 runs (security, updates, wave)
      """
    When I ask when "wave" is due at "2026-12-18T02:41:00Z"
    Then the answer is "none"

  Scenario Outline: What says when a run starts has no place in one that only a person starts
    Given the run "wave" in "fleet-runs.json" is {"workflow": "Sustenaut/release-controlplane/.github/workflows/release-wave.yml", "by_hand": true}
    And the run "wave" in "fleet-runs.json" has <key> set to <value>
    When I run "pubfleet fleet-runs check fleet-runs.json"
    Then it fails
    And stderr mentions "run wave: <says>"

    Examples:
      | key                | value              | says                                                                     |
      | at                 | ["02:41"]          | by_hand means only a person starts it, so it takes no at                 |
      | days               | ["mon"]            | by_hand means only a person starts it, so it takes no days               |
      | when               | {"changed": ["x"]} | by_hand means only a person starts it, so it takes no when               |
      | late_after_minutes | 60                 | by_hand means only a person starts it, so it takes no late_after_minutes |
      | by_hand            | false              | by_hand must be true, or left out                                        |

  Scenario: `set` gives a run that only a person starts no times
    Given the run "wave" in "fleet-runs.json" is {"workflow": "Sustenaut/release-controlplane/.github/workflows/release-wave.yml", "by_hand": true}
    When I run "pubfleet fleet-runs set wave --at 03:00 fleet-runs.json"
    Then it fails
    And stderr mentions "not written, fleet-runs.json would be refused"

  Scenario: A run name that isn't lower case fails the check
    Given the run "updates" in "fleet-runs.json" is renamed "Updates"
    When I run "pubfleet fleet-runs check fleet-runs.json"
    Then it fails
    And stderr mentions "run Updates: the name must be lower case letters, digits and -"

  Scenario: A file that is not JSON fails the check
    Given a file "bad.json" holding "{"
    When I run "pubfleet fleet-runs check bad.json"
    Then it fails
    And stderr mentions "bad.json can't be read as JSON"

  Scenario: A file of another version fails the check
    Given a file "bad.json" holding "{"version": 2, "runs": {}}"
    When I run "pubfleet fleet-runs check bad.json"
    Then it fails
    And stderr mentions "version must be 1"

  # --- The owner and the workflows -----------------------------------------------------

  Scenario: Another owner's workflow fails the check with --owner
    When I run "pubfleet fleet-runs check --owner schryer fleet-runs.json"
    Then it fails
    And stderr mentions "run security: Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml is not schryer's"

  Scenario: The owner's own workflows pass, whatever the case
    When I run "pubfleet fleet-runs check --owner sustenaut fleet-runs.json"
    Then it succeeds

  Scenario: A workflow that declares each input passes
    Given the workflow "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml" in "workflows" declares the inputs "passes"
    When I run "pubfleet fleet-runs check --workflows workflows fleet-runs.json"
    Then it succeeds

  Scenario: An input the workflow doesn't declare fails the check
    Given the workflow "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml" in "workflows" declares the inputs "pubrules"
    When I run "pubfleet fleet-runs check --workflows workflows fleet-runs.json"
    Then it fails
    And stderr mentions "run updates: Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml declares no input passes"

  Scenario Outline: What a run asks of the person who starts it is an input of the workflow too
    Given the run "updates" in "fleet-runs.json" has asks set to {"package": "due"}
    And the workflow "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml" in "workflows" declares the inputs "<inputs>"
    When I run "pubfleet fleet-runs check --workflows workflows fleet-runs.json"
    Then it <ends>

    Examples:
      | inputs          | ends     |
      | passes, package | succeeds |
      | passes          | fails    |

  Scenario Outline: An input the workflow requires, with no default, must have a value: <case>
    Given the run "updates" in "fleet-runs.json" has <part> set to <value>
    And the workflow "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml" in "workflows" requires the input "package"<default>
    When I run "pubfleet fleet-runs check --workflows workflows fleet-runs.json"
    Then it <ends>
    And stderr <says> "fleet-nightly.yml requires the input package and gives it no default"

    Examples:
      | case                 | part   | value               | default               | ends     | says             |
      | asked for            | asks   | {"package": "due"}  |                       | fails    | mentions         |
      | neither asked nor given | inputs | {"passes": "all"} |                       | fails    | mentions         |
      | it has a default     | asks   | {"package": "due"}  | , with the default "" | succeeds | does not mention |

  Scenario: An input the workflow requires passes where each run gives it
    Given the run "updates" in "fleet-runs.json" has inputs set to {"package": "x"}
    And the run "security" in "fleet-runs.json" has inputs set to {"package": "x"}
    And the workflow "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml" in "workflows" requires the input "package"
    When I run "pubfleet fleet-runs check --workflows workflows fleet-runs.json"
    Then it succeeds

  Scenario: A workflow that can't be dispatched fails the check
    Given the workflow "Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml" in "workflows" runs only on a schedule
    When I run "pubfleet fleet-runs check --workflows workflows fleet-runs.json"
    Then it fails
    And stderr mentions "has no workflow_dispatch, so it can't be started"

  Scenario: A workflow the caller didn't fetch fails the check
    Given a directory "workflows"
    When I run "pubfleet fleet-runs check --workflows workflows fleet-runs.json"
    Then it fails
    And stderr mentions "run security: Sustenaut/release-controlplane/.github/workflows/fleet-nightly.yml is not in the --workflows directory"

  # --- Changing when a run starts, as a person or a scheduler does ------------------------

  Scenario: `set` changes a run's times and writes the file in its one form
    When I run "pubfleet fleet-runs set updates --at 03:10,15:10 --late-after 120 fleet-runs.json"
    Then it succeeds
    And it prints:
      """
      fleet-runs.json: run updates at 03:10, 15:10, late after 120 minutes
      """
    And the run "updates" in "fleet-runs.json" starts at "03:10, 15:10"
    And "fleet-runs.json" is in its canonical form
    And "pubfleet fleet-runs check fleet-runs.json" still succeeds

  Scenario: `set` narrows a run to some days, and every widens it again
    When I run "pubfleet fleet-runs set updates --days sat,sun fleet-runs.json"
    And I run "pubfleet fleet-runs set updates --days every fleet-runs.json"
    Then it succeeds
    And the run "updates" in "fleet-runs.json" has no days

  Scenario: --check says that the file would change, and changes nothing
    When I run "pubfleet fleet-runs set updates --at 03:10 --check fleet-runs.json"
    Then the exit code is 1
    And the run "updates" in "fleet-runs.json" starts at "02:41"

  Scenario: --check ends with 0 when the file says it already
    When I run "pubfleet fleet-runs set updates --at 03:10 fleet-runs.json"
    And I run "pubfleet fleet-runs set updates --at 03:10 --check fleet-runs.json"
    Then it succeeds

  Scenario: `set` refuses what the check would, and writes nothing
    When I run "pubfleet fleet-runs set updates --at 02:41,04:00 fleet-runs.json"
    Then it fails
    And stderr mentions "not written, fleet-runs.json would be refused"
    And the run "updates" in "fleet-runs.json" starts at "02:41"

  Scenario: `set` doesn't add a run
    When I run "pubfleet fleet-runs set sweep --at 03:00 fleet-runs.json"
    Then it fails
    And stderr mentions "has no run sweep; adding a run is a person's edit"

  # --- When a run falls due --------------------------------------------------------------

  Scenario Outline: A run is due from its time until its lateness runs out
    Given the run "updates" in "fleet-runs.json" has at set to ["02:41", "14:41"]
    And the run "updates" in "fleet-runs.json" has late_after_minutes set to 60
    When I ask when "updates" is due at "<now>"
    Then the answer is "<due>"

    Examples:
      | now                  | due                  |
      | 2026-12-18T02:40:59Z | none                 |
      | 2026-12-18T02:41:00Z | 2026-12-18T02:41:00Z |
      | 2026-12-18T03:40:00Z | 2026-12-18T02:41:00Z |
      | 2026-12-18T03:41:00Z | none                 |
      | 2026-12-18T14:50:00Z | 2026-12-18T14:41:00Z |
      | 2026-12-19T00:00:00Z | none                 |

  Scenario: A time just before midnight is still due after it
    Given the run "updates" in "fleet-runs.json" has at set to ["23:50"]
    When I ask when "updates" is due at "2026-12-19T00:30:00Z"
    Then the answer is "2026-12-18T23:50:00Z"

  Scenario: Days narrow the times
    Given the run "updates" in "fleet-runs.json" has days set to ["mon"]
    When I list the times "updates" falls due from "2026-12-18T00:00:00Z" to "2026-12-29T00:00:00Z"
    Then the answer is "2026-12-21T02:41:00Z 2026-12-28T02:41:00Z"

  Scenario: A run started only by a change has no times
    Given the run "updates" in "fleet-runs.json" has no at
    And the run "updates" in "fleet-runs.json" has when set to {"changed": ["state.json"]}
    When I list the times "updates" falls due from "2026-12-18T00:00:00Z" to "2026-12-19T00:00:00Z"
    Then the answer is "none"
