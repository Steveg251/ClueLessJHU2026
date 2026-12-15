# Clue-Less

Team Spare Time's version of Clue-Less for 605.601 Foundations of Software Engineering at Johns Hopkins.
It's a simpler version of Clue that 3 to 6 players can play from their own computers.

Team: Jonathan Osborne, Riley Prevost, Steve George, Gabriel Iglesias Maldonado

## Files

| File | Description |
|---|---|
| `server_v2.py` | Runs the game, checks the rules, and sends updates to everyone |
| `game.py` | Keeps track of the players, cards, case file, and whose turn it is |
| `player.py` | The Player class |
| `rules.py` | The board, cards, starting spots, and rule checks |
| `messages.py` | The message format the client and server both use |
| `lobby.py` | The start screen and lobby (run this to play) |
| `board_v2.py` | The game board |
| `network_client.py` | Keeps the connection to the server open |
| `tests/` | Unit and integration tests |

## Install

1. Install Python 3. Tkinter comes with it on Windows and Mac (on Linux you may need `sudo apt install python3-tk`).
2. Install websockets:

       pip install websockets

## Start the server

On the computer hosting the game:

    python3 server_v2.py                  # only players on this computer can join
    python3 server_v2.py <Tailscale IP>   # players on other computers can join too

The server prints the command players need to join. To play on different computers, everyone has to be on the same Tailscale network.

## Join the game

Each player runs:

    python3 lobby.py <your name>                 # same computer as the server
    python3 lobby.py <your name> <server's IP>   # different computer

1. Click **Start Game** to go to the lobby.
2. The first player to join is the host and always plays Miss Scarlet.
3. Everyone else picks a character.
4. Once there are at least 3 players and everyone has a character, the host clicks **Start Game**.

## How to play

**Turns** go Scarlet, Mustard, White, Green, Peacock, Plum. Characters nobody picked stay on the board but get skipped. You only see the actions you can take right now.

**Moving**
- Click a space outlined in green.
- Only one character can be in a hallway. Rooms can hold anyone.
- Click the yellow square in a corner room to use the secret passage.
- If you start your turn in a hallway, you have to move into a room and make a suggestion.

**Suggestions**
- Pick a suspect and weapon under **Your Picks** in the notebook, then click **Make Suggestion**.
- The room is the one you're in, and the suspect gets moved there.
- You can only suggest after moving into a room, or if someone else's suggestion moved you there.

**Disproving**
- Players get asked in turn order.
- If you have a matching card, a window pops up so you can pick one to show.
- Only the person who made the suggestion sees the card. Everyone else just sees who disproved it, or that nobody could.

**Accusations**
- Pick a suspect, weapon, and room under **Your Picks**, then click **Make Accusation**.
- If you're right, you win and everyone sees the case file.
- If you're wrong, you see the case file and you're out. You can't move, suggest, or accuse anymore, but you still have to disprove. If you were in a hallway, you get moved into a room.
- If everyone else is out, the last player left wins.

**End Turn** passes the turn to the next player.

**Notebook**
- **Ruled out:** check off cards you've eliminated.
- **Your Picks:** your suspect, weapon, and room. Click a pick again to clear it.
- **Your Cards:** the cards in your hand.

**Player Messaging** lets you chat with everyone, or with one player using **Send to**.

**Game Action Log** shows everything that happens. When the game ends, you can save it as a .txt file.

**If someone disconnects** during the game, everyone gets told, their turns get skipped, and if they need to disprove, their first matching card is shown for them.

## Running the tests

From the project folder:

    python3 -m unittest discover -s tests

The board and lobby tests need a display, and the network tests need websockets. Anything your computer can't run gets skipped.
