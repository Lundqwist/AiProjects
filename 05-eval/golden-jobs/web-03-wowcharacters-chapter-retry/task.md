The client's site WowCharacters (ASP.NET Core 8, `WowCharacters.csproj`) shows the client's WoW characters and
their stories. The StoryMaker program posts new chapters to it with `POST /api/{game}/story?c=<key>` (see
`Program.cs`), and they are saved by `CharacterStore.SaveChapter` in `Characters.cs`. Two changes to saving:

1. **Retries make copies.** When the connection drops after StoryMaker has posted a new chapter, it posts it
   again, and the story gets the same chapter twice. From now on StoryMaker says which number a new chapter is
   meant to get: `{ "markdown": "...", "chapter": 7 }` when the story has chapters 1-6. `SaveChapter` must
   accept the number right after the last chapter (the highest number the story has) and save the text as that chapter, and the API answers 200
   with `{ "key": ..., "chapter": 7 }`, like any other save. A retry with `"chapter": 7` then finds chapter 7
   and replaces it, so no copy appears. A story without chapters starts at 1.
   A number further ahead (9 when the last chapter is 6), 0 or a negative number is refused: `SaveChapter`
   throws an `ArgumentException` and saves nothing, and the API answers 400 with
   `{ "error": "There is no chapter 9." }` (the number that was asked for).
   Posting without a number keeps adding after the last chapter, and a number of an existing chapter keeps
   replacing it, as now.

2. **No history copy for an unchanged chapter.** When a chapter is replaced with the text it already has,
   leave the file alone and put no copy in `stories/<game>/.history/`. Texts count as the same when they only
   differ in line endings (`\r\n` or `\n`) or in spaces and blank lines at the very start or end, since that is
   how the file is saved anyway. A real change is saved with a history copy, as now.

`SaveChapter` keeps its signature (it returns the chapter's number). `dotnet build` must pass.
