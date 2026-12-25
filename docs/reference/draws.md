# Draw rules

Tabbit draws preliminary British Parliamentary rounds by section 36 of the
[WUDC constitution](https://www.worlddebating.org/constitution). The numbers in parentheses are its
subsections as they stood on 15 December 2026. [About the draw](../explanation/draws.md) gives the
reasons for the rules.

## What a draw uses

A draw uses three facts about each team in it, taken from the rounds before the one being drawn.
Nothing else about a team affects it (36.2.8).

| Fact        | Where it comes from                                      |
| ----------- | -------------------------------------------------------- |
| Team points | The team's total on the ballots as they now stand.       |
| Pull-ups    | The number of draws in which the team was pulled up.     |
| Positions   | The number of times the team was drawn in each position. |

## Brackets

A bracket is a set of debates for the teams on one number of team points, along with any teams
pulled up to fill them. The constitution calls a bracket a pool.

1. Tabbit ranks the teams by team points, highest first, and teams on the same points by pull-ups,
   fewest first (36.2.6A). Teams equal on both are tied.
2. It cuts the ranking into fours from the top. Each four adds a debate to the bracket for the team
   points of its first team, and its teams join that bracket (36.2.1 to 36.2.3).
3. Tied teams can change places with each other. No other team can change bracket (36.2.7).
4. A team in a bracket above its own team points is pulled up, which the constitution calls
   promoted. The draw records which teams were.

## Evenness

The cost to a team of taking a position says how uneven its positions would then be. Count the
team's debates in each of the four positions, including this one, and call the total $n$.

1. Multiply each count by four and take away $n$.
2. Square each of the four results and add the squares up.
3. Square that sum.

For example, a team that has been opening government once would pay these costs for its next
position:

| Next position            | Counts     | Cost                               |
| ------------------------ | ---------- | ---------------------------------- |
| Opening government again | 2, 0, 0, 0 | $(6^2 + 2^2 + 2^2 + 2^2)^2 = 2304$ |
| Any other position       | 1, 1, 0, 0 | $(2^2 + 2^2 + 2^2 + 2^2)^2 = 256$  |

The cost of a draw is the total of its teams' costs. A most even draw is one with the lowest cost of
all the draws that the brackets allow (36.2.6).

## Chance

Two random choices make a draw.

1. The first says who is pulled up. Where a bracket takes only some of the teams that are tied, the
   choice says which of them it takes. One choice covers every bracket. Every choice with which a
   most even draw can be made has the same chance (36.2.3). A team's chance of being pulled up is
   the share of those choices that it is in, so tied teams do not always have the same chance.
2. The second forms each bracket's teams into debates and gives them positions. Every way of doing
   so that keeps the draw a most even one has the same chance (36.2.4 and 36.2.5).

Once the pulled-up teams are chosen, each bracket is formed on its own. The chance of a draw is 1 in
the number of choices of who is pulled up, multiplied by the number of ways to form each bracket
that its choice leaves. Two draws with the same debates are the same draw, whatever order the
debates are in.

Before the first round every draw is a most even one, so every draw has the same chance (36.1).
