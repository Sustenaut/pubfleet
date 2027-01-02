Feature: pubfleet's command line says what each command is for, and keeps what other programs read
  It is built with pubcli, whose own suite covers what every program of ours does alike. Most of
  pubfleet's commands are steps of a workflow, which reads what they print line by line.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Scenario: A person and an LLM are offered what reads, and the one file they may change
    When I run "pubfleet --describe"
    Then the commands for a person and an LLM are:
      | command          | writes |
      | fleet-runs check | no     |
      | fleet-runs set   | local  |
      | floors check     | no     |
      | healing check    | no     |
      | state check      | no     |
      | state repos      | no     |
    And every other command is for a machine only
    And the help lists none of those

  Scenario: Every pubfleet call in the workflows and the nightly's scripts is one it has
    When I run "pubfleet --describe"
    Then each call in ".github/workflows" and ".github/nightly" names a command, its options and all it requires
    And each of them that changes something on GitHub or in storage says --yes

  Scenario: No pubfleet command that the nightly changed the words of stands in nightly.yml or the workflows it calls
    # A control plane runs these files at a commit of its own with the newest pubfleet, so words
    # that change belong in the scripts, which come with that pubfleet.
    When I run "pubfleet --describe"
    Then nightly.yml and the workflows it calls themselves call only "cycles, freshness, nightly-causes"

  Scenario: What a workflow puts in its outputs is one line of plain JSON
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": true}}}"
    When I run "pubfleet state repos govern"
    Then stdout is the one line "{"repositories":[{"repo":"o/one","protect":false,"govern":true}]}"

  Scenario: A role that is none is a usage error
    Given a file "state.json" holding "{"owner": "o", "repos": {}}"
    When I run "pubfleet state repos everyone"
    Then the exit code is 2
    And stderr mentions "ROLE is one of board, govern, deploy, not 'everyone'"

  Scenario: A file that is not there is told from one that is wrong
    When I run "pubfleet fleet-runs check"
    Then the exit code is 66
    And stderr mentions "fleet-runs.json is not there"

  Scenario: A file outside the working directory is refused
    When I run "pubfleet state check /etc/hostname"
    Then the exit code is 2
    And stderr mentions "the state file"

  Scenario Outline: What can't be known before it is done takes no --check
    When I run "pubfleet <command> --check"
    Then the exit code is 2
    And stderr mentions "takes no --check"

    Examples:
      | command                 |
      | heal floors floors.json |
      | in-step                 |

  Scenario Outline: What sets GitHub's variables <what>
    Given GitHub's variables <state> what the state says
    When variables set is run with "<options>"
    Then it ends with <code>, having <done>

    Examples:
      | what                                  | state       | options   | code | done                         |
      | sets them at once, when told to       | differ from | --yes     | 0    | set them                     |
      | shows them, and sets none to try      | differ from | --dry-run | 0    | shown them                   |
      | sets none that nobody agreed to       | differ from |           | 77   | shown them                   |
      | has nothing to ask when none differ   | are         |           | 0    | shown them                   |

  Scenario: --check says how many repositories the state file lacks, and adds none
    Given a file "state.json" holding "{"owner": "o", "repos": {"one": {"board": true, "protect": false, "govern": false}}}"
    And the owner "o" has "one" and "two"
    When state discover is run with "--check"
    Then it ends with 1, having printed "1"
    And the file "state.json" is as it was

  Scenario: Two lines that GitHub and the wave workflows look for start their line, and -q leaves them out
    When pubfleet notes "::warning::one" and "order: two"
    Then each stands at the start of its line
    And with -q neither is said, and a problem still is

  Scenario: A service that doesn't answer is no bug of pubfleet's
    Given the integration behind "nightly-causes" can't be reached
    When nightly-causes is run
    Then it ends with 69, and doesn't ask for a report
