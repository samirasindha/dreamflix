# Recording the DreamFlix demo (about 75 seconds)

The goal is one clip that shows the three things recruiters care about:
a real full-stack app, an AI agent using it through MCP, and the screen
updating live while the agent works.

## Before you record

1. `./scripts/dev.sh` and open http://localhost:3000 in a clean browser
   window (hide bookmarks, zoom to 110 percent so text is readable).
2. Sign up as a fresh account (for example "Samira", demo@example.com).
3. Assistant page: make a token, copy the config into Claude Desktop
   (Settings, Developer, Edit Config), restart Claude Desktop, and check the
   DreamFlix tools show up in the tools menu.
4. Put the browser and Claude Desktop side by side, browser on the left.
5. Turn on Do Not Disturb.

## Shot list

| Time | On screen | What happens |
|---|---|---|
| 0:00 | Home page | Let "Tonight's pick" play a second. Scroll the rows; point out the dashed "not dreamed yet" tiles. |
| 0:10 | A ready title | Click Into the Spiral, it plays. Drag the scrubber to show seeking. |
| 0:18 | Search | Type "bak" in search: The Tiny Bakery appears while typing. |
| 0:25 | My list (empty) | Click My list so the empty list is on screen. |
| 0:28 | Claude Desktop | Type: **Find me something cozy on DreamFlix and add the two best ones to my list.** |
| 0:35 | Both | Claude calls list_tags / search_titles, then add_to_watchlist twice. On the left the toast appears and cards pop into My list with no reload. |
| 0:50 | Claude Desktop | Type: **Actually, take the robot one off.** The card disappears on the left. |
| 0:58 | Assistant page | Show the token's "Last used" time, then click Revoke. |
| 1:05 | Claude Desktop | Ask it to add something again: it reports the token was rejected. |
| 1:12 | End | Back to the home page. |

## Recording

- Mac: Cmd+Shift+5, "Record Selected Portion", drag around both windows.
- Make a GIF for the README (about 1.5x speed, 960 px wide):

```
ffmpeg -i demo.mov -vf "setpts=PTS/1.5,fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse" docs/dreamflix-demo.gif
```

Keep the GIF under about 8 MB so GitHub shows it inline; lower the fps or
width if it's bigger.
