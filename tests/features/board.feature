Feature: The board grades every listed repository A to E
  `pubfleet board` reads the repositories a repos file
  list, reads each through one connector per source, and grades them by
  src/pubfleet/board/rules.json: Quality and Security start at SonarQube
  Cloud's letters and Delivery at A, each taking a letter off per notch,
  never below E. The rules are tested on plain fact files, each connector
  against recorded responses, and the command on a recording of a whole
  build.

  Background:
    Given a scratch directory
    And the program under test is "pubfleet"

  Scenario: A repository with nothing wrong grades A
    Given the facts of a package with nothing wrong
    When I grade them
    Then Quality is "A", Security is "A", Delivery is "A" and overall "A"
    And no grade lists a notch

  Scenario: Quality starts at Sonar's worse rating of reliability and maintainability
    Given the facts of a package with nothing wrong
    And Sonar rates reliability "B", maintainability "C" and security "B"
    When I grade them
    Then Quality is "C", Security is "B", Delivery is "A" and overall "C"
    And Quality starts at "C" from "SonarQube Cloud: reliability B, maintainability C"

  Scenario: No Sonar analysis starts at A and takes a notch, for Quality and Security
    Given the facts of a package with nothing wrong
    And SonarQube Cloud has no analysis of it
    When I grade them
    Then Quality is "B", Security is "B", Delivery is "A" and overall "B"
    And Quality's notches are "No SonarQube Cloud analysis"
    And Security's notches are "No SonarQube Cloud analysis"

  Scenario: Each other tool with findings takes a letter from its category
    Given the facts of a package with nothing wrong
    And main's last CI run has the failed jobs "ci / gates, ci / test (windows-latest), ci / audit"
    And it has 2 open Dependabot alerts
    When I grade them
    Then Quality is "C", Security is "C", Delivery is "B" and overall "C"
    And Quality lists the notch "format and lint has findings on main: ci / gates failed"
    And Security lists the notch "2 open Dependabot alerts"
    And Delivery lists the notch "Main's last CI run (ci.yml) is failure"

  Scenario: A public repository scoring under 7 on Scorecard takes a security notch
    Given the facts of a package with nothing wrong
    And OpenSSF Scorecard scores it 5.4
    When I grade them
    Then Security is "B"
    And Security lists the notch "OpenSSF Scorecard 5.4, below 7; Branch-Protection"

  Scenario: Alerts that are switched off are listed with no notch
    Given the facts of a package with nothing wrong
    And its Dependabot alerts could not be read, "Dependabot alerts are disabled for this repository. (HTTP 403)"
    When I grade them
    Then Security is "A"
    And Security lists the note "Dependabot alerts not read: Dependabot alerts are disabled for this repository. (HTTP 403)"

  Scenario: Secret scanning or push protection off takes a security notch
    Given the facts of a package with nothing wrong
    And its secret scanning is "enabled" and its push protection "disabled"
    When I grade them
    Then Security is "B"
    And Security lists the notch "push protection off"

  Scenario: Both off still take one notch, and name both
    Given the facts of a package with nothing wrong
    And its secret scanning is "disabled" and its push protection "disabled"
    When I grade them
    Then Security is "B"
    And Security lists the notch "Secret scanning and push protection off"

  Scenario: A private repository isn't marked down for what it can't have
    Given the facts of a package with nothing wrong
    And it is a private repository
    And its secret scanning is "disabled" and its push protection "disabled"
    When I grade them
    Then Security is "A"
    And Security lists the note "Secret scanning settings: not available on a private repository without GitHub Advanced Security"

  Scenario: A token that can't read them notes it, with no notch
    Given the facts of a package with nothing wrong
    And its secret scanning settings can't be read
    When I grade them
    Then Security is "A"
    And Security lists the note "Secret scanning settings not read: this token can't see it"

  Scenario: A package behind on pubrules, ungoverned and with open issues grades D
    Given the facts of a package with nothing wrong
    And it pins pubrules "0.12.0" where the latest is "0.14.2"
    And it is not governed and has no nightly workflow
    And it has 3 open issues
    When I grade them
    Then Delivery is "D"
    And Delivery lists, in order, "pubrules 0.12.0, latest 0.14.2", "3 open issues", "Not governed, and no nightly run in 2 days"

  Scenario: A package not integrated with pubrel, unreleased for two months
    Given the facts of a package with nothing wrong
    And it has no release.json, so is not integrated with pubrel
    And its last release was "v0.3.1" on "2026-08-01T10:00:00Z"
    When I grade them
    Then Delivery is "C"
    And Delivery lists the notch "Not integrated with pubrel"
    And Delivery lists the notch "Last release v0.3.1 on 2026-08-01, over 61 days ago"

  Scenario: A service is graded on observability and live testing, not on pubrel
    Given the facts of a service with nothing wrong
    When I grade them
    Then Quality is "A", Security is "A", Delivery is "A" and overall "A"

  Scenario: A service without a health URL or a recent green live test takes two notches
    Given the facts of a service with nothing wrong
    And its live block declares no health URL
    And its live test last passed at "2026-10-25T09:00:00Z"
    When I grade them
    Then Delivery is "C"
    And Delivery lists the notch "No health URL in pubrules.json's live block"
    And Delivery lists the notch "live.yml last passed 2026-10-25 09:00, over 24 h ago"

  Scenario: A service whose health URL does not answer takes the observability notch
    Given the facts of a service with nothing wrong
    And its health URL answered 503
    When I grade them
    Then Delivery is "B"
    And Delivery lists the notch "https://example.eu/health answered 503"

  Scenario: Protection that differs from pubrules' takes a notch, and a private repository's plan limit says so
    Given the facts of a service with nothing wrong
    And it is private and GitHub's plan gives it no rulesets
    When I grade them
    Then Delivery is "B"
    And Delivery lists the notch "No ruleset: Upgrade to GitHub Pro or make this repository public to enable this feature. (HTTP 403) (a GitHub plan limit)"

  Scenario: A grade never goes below E, but lists every notch
    Given the facts of a package with nothing wrong
    And it pins pubrules "0.12.0" where the latest is "0.14.2"
    And it is not governed and has no nightly workflow
    And it has 3 open issues
    And it has no release.json, so is not integrated with pubrel
    And its last release was "v0.3.1" on "2026-08-01T10:00:00Z"
    And main's last CI run has the failed jobs "ci / osv"
    And its protection differs: "does not require ci / passed (app 15368)"
    When I grade them
    Then Delivery is "E"
    And Delivery takes 7 notches
    And the overall grade is "E"

  Scenario: Other rules can drop a notch
    Given the facts of a package with nothing wrong
    And it has 3 open issues
    And rules without the "issues" notch
    When I grade them
    Then Delivery is "A"

  Scenario: Rules naming a notch pubfleet does not have are refused
    Given rules with a delivery notch "coffee"
    When the rules are loaded
    Then it is refused, saying "no delivery notch coffee"
    And the refusal is a "ValueError"

  Scenario: Rows sort worst first
    Given graded rows "a/one" "B" with 1 notch, "a/two" "E" with 6 notches, "a/three" "B" with 3 notches
    When I order them
    Then the order is "a/two, a/three, a/one"

  Scenario: The repos connector reads a repos file
    Given recorded responses from the build recording
    When the repos connector reads "repos.json"
    Then it lists "example-org/pubthing, example-org/site-thing, example-org/private-thing"
    And "example-org/pubthing" is governed
    And every call is recorded with its connector, method, endpoint and time

  Scenario: The github connector reads a repository's files, issues and alerts
    Given recorded responses from the build recording
    When the github connector reads "example-org/pubthing"
    Then its visibility is "public"
    And its pubrules.json has the kind "rust"
    And it has 1 open issue, the pull request it lists not counted
    And its Dependabot alerts could not be read: "Dependabot alerts are disabled for this repository. (HTTP 403)"
    And its latest release is "v1.4.0"
    And every call is recorded with its connector, method, endpoint and time

  Scenario: The actions connector reads main's runs and their jobs
    Given recorded responses from the build recording
    When the actions connector reads main's runs of "example-org/pubthing"
    Then the newest run is "ci.yml", "success"
    And its jobs include "ci / gates" "success"

  Scenario: The sonarcloud connector reads ratings as letters, and no project as none
    Given recorded responses from the build recording
    When the sonarcloud connector reads "example-org/pubthing" and "example-org/site-thing"
    Then "example-org/pubthing" rates reliability "A", maintainability "B" and security "A"
    And "example-org/site-thing" has no ratings, and no note

  Scenario: The scorecard connector reads a score, and an unscored repository as none
    Given recorded responses from the build recording
    When the scorecard connector reads "example-org/pubthing" and "example-org/site-thing"
    Then "example-org/pubthing" scores 6.1
    And "example-org/site-thing" is not scored

  Scenario: The live connector says whether a health URL answers
    Given recorded responses from the build recording
    When the live connector reads "https://visit.example.eu/health" and "https://down.example.eu/health"
    Then the first answers 200 and the second does not answer

  Scenario: pubfleet board writes board.json and index.html from a recorded build
    Given a file "recorded.json" copied from "tests/fixtures/board/recorded.json"
    And a file "repos.json" copied from "tests/fixtures/board/repos.json"
    When I run "pubfleet board --output site --replay recorded.json --repos repos.json"
    Then it succeeds
    And it prints "3 repos:"
    And "site/board.json" lists the repositories worst first
    And every fact and notch in "site/board.json" names calls that board.json records
    And "site/index.html" shows "example-org/private-thing" as private, with its grades
    And the file "site/index.html" includes "github · open_issues"
    And "site/index.html" loads no script

  Scenario: What --record keeps, --replay builds the same board from
    Given recorded responses from the build recording
    When I build the board while recording it, then build it again from that recording
    Then the two boards grade every repository the same, from the same calls

  Scenario: Only the connectors can reach the network
    When I read the board's modules outside its connectors
    Then none imports urllib, http, socket, ssl or subprocess

  Scenario Outline: The board reads a pubrules pin by commit, or the older pin by tag, under any owner
    When the board reads the pin "<line>"
    Then it reads owner "<owner>", version "<version>" and commit "<commit>"

    Examples:
      | line                                                                                                            | owner       | version | commit                                   |
      | uses: example-org/pubrules/.github/workflows/rust-ci.yml@0f3574a72707a46bae149d3ed7a4644b4837795a # v0.15.2       | example-org | 0.15.2  | 0f3574a72707a46bae149d3ed7a4644b4837795a |
      | uses: example-org/pubrules/.github/workflows/rust-ci.yml@v0.15.1                                                  | example-org | 0.15.1  | none                                     |
      | uses: example-org/pubrules/.github/workflows/job-rust-test.yml@0f3574a72707a46bae149d3ed7a4644b4837795a # v0.15.2 | example-org | 0.15.2  | 0f3574a72707a46bae149d3ed7a4644b4837795a |
      | uses: sustenaut/pubrules/.github/workflows/rust-ci.yml@0f3574a72707a46bae149d3ed7a4644b4837795a # v0.16.0         | sustenaut   | 0.16.0  | 0f3574a72707a46bae149d3ed7a4644b4837795a |
      | uses: Sustenaut/pubrules/.github/workflows/job-rust-test.yml@v0.16.0                                              | Sustenaut   | 0.16.0  | none                                     |

  Scenario: A data repository is graded on alerts, settings and protection only
    Given the facts of a package with nothing wrong
    And its profile is "data"
    And SonarQube Cloud has no analysis of it
    And main's last CI run has the failed jobs "ci / test, ci / audit"
    When I grade them
    Then Quality is "A", Security is "A", Delivery is "A" and overall "A"
    And Delivery lists the note "Upkeep: Main's last CI run (ci.yml) is failure"

  Scenario: A data repository's alerts still take a letter
    Given the facts of a package with nothing wrong
    And its profile is "data"
    And it has 2 open Dependabot alerts
    When I grade them
    Then Security is "B"
    And Security lists the notch "2 open Dependabot alerts"

  Scenario: A service is graded on its health and live test though its pubrules.json says package
    Given the facts of a package with nothing wrong
    And its profile is "service"
    When I grade them
    Then Delivery is "C"
    And Delivery lists the notch "No health URL in pubrules.json's live block"

  Scenario: A tool without a Sonar analysis takes no notch for it
    Given the facts of a package with nothing wrong
    And its profile is "tool"
    And SonarQube Cloud has no analysis of it
    When I grade them
    Then Quality is "A", Security is "A", Delivery is "A" and overall "A"

  Scenario: A profiled repository's issues are named by the labels that count
    Given the facts of a package with nothing wrong
    And its profile is "package"
    And it has 2 open issues
    When I grade them
    Then Delivery lists the notch "2 open issues labelled bug or security"

  Scenario: A service by its profile is not asked for pubrel, whatever pubrules.json says
    Given the facts of a service with nothing wrong
    And pubrules.json doesn't say it is a service
    And its profile is "service"
    When I grade them
    Then Delivery is "A"

  Scenario: A service by its profile that has a release.json is asked for pubrel
    Given the facts of a service with nothing wrong
    And it has a release.json and no pubrel pin
    And its profile is "service"
    When I grade them
    Then Delivery lists the notch "Not integrated with pubrel"

  Scenario: A build tool's lint, tests and Sonar quality take no letter
    Given the facts of a package with nothing wrong
    And Sonar rates reliability "C", maintainability "C" and security "A"
    And main's last CI run has the failed jobs "ci / lint, ci / test"
    And its profile is "tool"
    When I grade them
    Then Quality is "A"
    And Quality lists the note "Upkeep: SonarQube Cloud: reliability C, maintainability C"

  Scenario: A profile the rules don't have is graded on every open issue
    Given the facts of a package with nothing wrong
    And it has 3 open issues
    And its profile is "nothing-known"
    When I grade them
    Then Delivery lists the notch "3 open issues"

  Scenario: A data repository says Sonar is not read for it
    Given the facts of a package with nothing wrong
    And its profile is "data"
    When I grade them
    Then Quality lists the note "SonarQube Cloud is not read for this profile"

  Scenario: state.json accepts exactly the profiles the rules have
    When I read the names of the rules' profiles
    Then they are the profiles state.json accepts

  Scenario: A private repository with no merge queue is not marked down for it
    Given a private repository whose ruleset has no merge queue, as pubrules protect leaves it
    When the board reads its protection
    Then its protection has no differences

  Scenario: A public repository with no merge queue is still marked down
    Given a public repository whose ruleset has no merge queue
    When the board reads its protection
    Then its protection differs by "no merge_queue rule"

  Scenario: With labels, only the open issues carrying one of them count
    Given open issues labelled "Bug", "docs" and nothing
    When the github connector counts the issues labelled bug or security
    Then it counts 1
