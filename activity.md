Activity



Goal: create an activity like game for multiple people to play.

Architecture: python, web server on localhost, frontend in html.

Rules of the game:

A number of teams registers first with a team name and a color. They all start at the beggining of the playing board.
To progress, they have to do challenges, which can be worth 3, 4 or 5 points (team chooses the difficulty). If a team successfully completes the challenge, they move
forwards for that number of fields as they challenge was worth.

Each field on the playing board has a dedicated activity: speaking, drawing or pantomime.
A certain member of the team takes the computer, chooses the difficulty and the app displays a word, that he must convey in speech, drawing or with pantomime. If other team members guess before the time passes, their team moves forward, otherwise not. 

A certain percentage of challenges are "open": in that case, all players in the game can guess the word, and whoever first guesses the word goes forward. Points are different in that case: there is no difficulty (3, 4, 5), the player of the same team promotes for 6 points and if other players guess they promote for 4 points and the acting team promotes for 2 points.

Languages:

Create a json format that will hold the dictionary of challenges. Support adding different languages.
By default, create a slovenian and an english dictionary, using LLM judgement for different words. Make sure the words (or phrases) get harder for higher difficulties. For challenges worth 5 points, that is almost always 2 words. Make sure the phrases used for pantomime provide a way for the player to create visual cues and are not too abstract. Create enough words that they do not come up multiple times, even across 3 or 4 games. 

Misc:

UI must allow players to choose whether the team was successful, or in the case of open challenge, which team (if any) was successful.
Player must choose when the timer starts, and at end of the timer a buzzer must play. If the team guesses earlier that the timer expired, allow for early timer end.

If a team promotes to a field with another team on it, the latter demotes for one point.



Starting parameters:
- group names and colors
- seconds per challenge
- percentage of open challenges
- language of the challenges




