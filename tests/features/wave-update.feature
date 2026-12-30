Feature: Between two tiers of a release wave, a repository moves to what the wave has just released
  The wave's one approval covers these updates, so each does as little as it can:
  the pins `pubrules wave-pins` moves, in one pull request that merges once its CI
  passes, by the nightly's rule for what merges by itself. Whatever happens, the
  engine gets an answer, and no pull request is left that could merge later.

  Scenario: Green, it merges at the commit CI passed, and asks for no release
    Given the repository releases "demo" by label
    And the wave's pubrules moves "tests/requirements.txt: one 1.0.0 -> 1.1.0"
    When the wave updates the repository
    Then the outcome is "merged", with the commit made and the merge
    And the pull request #7 is queued in main's merge queue at the head of "pubrules-wave"
    And no pull request is labelled
    And no pull request is closed

  Scenario Outline: <case>, the repository goes on as it is
    Given the repository releases a package
    And <given>
    When the wave updates the repository
    Then the outcome is "nothing", saying "<why>"
    And no pull request is made

    Examples:
      | case                             | given                                            | why                                |
      | It has every version             | the wave's pubrules moves nothing                | already has every version          |
      | Its pins can't move              | the wave's pubrules refuses, saying "no set"     | its pins stay: no set              |
      | It runs no pubrules that can     | no pubrules can move its pins                    | runs no pubrules                   |
      | Main moved                       | main moved after the clone                       | main moved since the wave took it  |

  Scenario: Where a person merges, no update is made
    Given the repository releases a package and deploys on merge
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    When the wave updates the repository
    Then the outcome is "nothing", saying "merge it when you are ready"
    And no pull request is made

  Scenario: Red checks close the pull request, and say which
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And CI fails on every commit
    When the wave updates the repository
    Then the outcome is "red", saying "u-failure"
    And the pull request #7 is closed for the wave

  Scenario: Checks that don't end within 45 minutes close it too, which says nothing of the code
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And CI takes 90 minutes
    When the wave updates the repository
    Then the outcome is "late", saying "CI did not finish within 45 minutes"
    And the pull request #7 is closed for the wave

  Scenario Outline: What the merge queue answers "<look>" is <outcome>
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And the merge queue answers "<look>"
    When the wave updates the repository
    Then the outcome is "<outcome>", saying "<why>"
    And the pull request #7 is closed for the wave

    Examples:
      | look       | outcome | why                         |
      | OPEN false | red     | the merge queue dropped it  |
      | OPEN true  | late    | queued to merge             |

  Scenario: GitHub refusing the queue is no answer about the code
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And GitHub refuses to queue the pull request
    When the wave updates the repository
    Then the outcome is "late", saying "GitHub refused"
    And the pull request #7 is closed for the wave

  Scenario Outline: A call GitHub doesn't answer stops the update there: <call>
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And GitHub doesn't answer "<call>"
    When the wave updates the repository
    Then the outcome is "late", saying "the update stopped"
    And CI is waited for <minutes> minutes
    And <closed>

    Examples:
      | call            | minutes | closed                                      |
      | pr list         | 0       | no pull request is closed                   |
      | pr view         | 1       | the pull request #7 is closed for the wave  |

  Scenario: A pull request GitHub made without an answer is found by its branch, and closed
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And GitHub makes the pull request #7 without answering
    When the wave updates the repository
    Then the outcome is "late", saying "the update stopped"
    And the pull request #7 is closed for the wave

  Scenario: One that merged just before it was closed is merged
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And the merge queue answers "OPEN true"
    And the pull request merges before it can be closed
    When the wave updates the repository
    Then the outcome is "merged", saying ""
    And its merge commit is the pull request's

  Scenario Outline: Closing is tried <tries> times, and <case>
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And CI fails on every commit
    And GitHub fails to close the pull request <fails> times
    When the wave updates the repository
    Then the outcome is "red", saying "<why>"
    And closing was tried <tries> times

    Examples:
      | case                            | fails | tries | why                                   |
      | may work the second time        | 1     | 2     | u-failure                             |
      | the answer says if it stays open | 9    | 5     | its pull request #7 is still open     |

  Scenario Outline: One an earlier wave left open is closed first, and if <case>, no update is made
    Given the repository releases a package
    And the wave's pubrules moves "one 1.0.0 -> 1.1.0"
    And an earlier wave left the pull request #5 open
    And <given>
    When the wave updates the repository
    Then the outcome is "<outcome>", saying "<why>"

    Examples:
      | case                 | given                                              | outcome | why                                |
      | it closes, or rather | GitHub fails to close the pull request 0 times      | merged  |                                    |
      | it stays open        | GitHub fails to close the pull request 9 times      | nothing | #5, of an earlier wave, is open    |

  Scenario Outline: An update that was stopped leaves nothing open: <case>
    Given an update was stopped after it opened #7
    And <given>
    When what it left open is closed
    Then the outcome is "<outcome>", saying "<why>"

    Examples:
      | case            | given                                           | outcome | why                                |
      | it is closed    | GitHub fails to close the pull request 0 times  | late    | its job stopped                    |
      | it had merged   | the pull request merges before it can be closed | merged  |                                    |
      | it stays open   | GitHub fails to close the pull request 9 times  | late    | its pull request #7 is still open  |

  Scenario: One that is closed in the end is no longer said to be open
    Given an update was stopped after it opened #7
    And its answer says that #7 is still open
    When what it left open is closed
    Then the outcome is "late", and its reason is only "its job stopped"

  Scenario: A fork's branch of the same name is nobody's update
    Given an update that ended by itself, and a fork's pull request #9 on the same branch
    When what it left open is closed
    Then no pull request is closed

  Scenario: A pubrules that needs newer packages says which
    Given the repository releases a package
    And no pubrules can move its pins, since "pubrules 0.84.0 has requirement pubint>=0.31, but you have pubint 0.30.0."
    When the wave updates the repository
    Then the outcome is "nothing", saying "has requirement pubint>=0.31"

  Scenario Outline: The pubrules that moves the pins is <which>
    Given the repository runs pubrules "<runs>"
    When I ask which pubrules moves its pins, the wave having released '<versions>'
    Then it answers "<version>"

    Examples:
      | which                                | runs   | versions                                   | version |
      | the one the wave released            | 0.83.0 | {"o/pubrules": "0.84.0", "o/a": "1.0.0"}   | 0.84.0  |
      | else the one the repository runs     | 0.83.0 | {"o/a": "1.0.0"}                           | 0.83.0  |
      | none where the repository runs none  |        | {"o/pubrules": "0.84.0"}                   |         |

  Scenario: The engine is told of every repository, one whose job stopped too
    Given the outcome of "o/a" is merged, and "o/b" left none
    When the wave's updates are reported
    Then the engine is told "o/a" is "merged" and "o/b" is "late"

  Scenario: The only answer there is, which GitHub unpacks without a folder, is read too
    Given the outcome of "o/a" is merged, and "o/b" left none
    And it is the only artifact, so it has no folder
    When the wave's updates are reported
    Then the engine is told "o/a" is "merged" and "o/b" is "late"

  Scenario: No repository's job answers for another, or speaks to the runner
    Given the outcome of "o/a" is merged, and "o/b" left none
    And the job of "o/a" also answers for "o/b", and its reason starts a line with "::error::"
    When the wave's updates are reported
    Then the engine is told "o/a" is "merged" and "o/b" is "late"
    And no line of the report starts with "::error::"

  Scenario: The engine is asked again while it does not answer
    Given the outcome of "o/a" is merged, and "o/b" left none
    And the engine does not answer at first
    When the wave's updates are reported
    Then the engine is told "o/a" is "merged" and "o/b" is "late"

  Scenario: An answer the engine refuses fails the job
    Given the outcome of "o/a" is merged, and "o/b" left none
    And the engine refuses the updates
    When the wave's updates are reported
    Then the report fails, saying "The engine refused the updates (409)"

  Scenario: Only the job that reports has the run's identity, and it runs nothing of a repository
    When I parse the workflow "wave-update.yml"
    Then only its job "report" may ask for an identity
    And that job clones no repository but pubfleet and takes no secret
    And its token for a repository is for that repository alone
    And a job that is stopped still closes what it left open, with a token of its own
