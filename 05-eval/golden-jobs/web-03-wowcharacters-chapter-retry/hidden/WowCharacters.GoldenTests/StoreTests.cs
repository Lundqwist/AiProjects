using WowCharacters;
using Xunit;

[assembly: CollectionBehavior(DisableTestParallelization = true)]

namespace WowCharacters.GoldenTests;

/// <summary>CharacterStore.SaveChapter on its own, in a temporary data folder.</summary>
public class StoreTests : IDisposable
{
    readonly string _dir = Path.Combine(Path.GetTempPath(), "wowchar-golden-" + Guid.NewGuid().ToString("N"));
    readonly CharacterStore _store;
    readonly CharacterEntry _hero = new() { Game = "forever", Name = "test-hero" };
    static readonly Game G = Game.Forever;

    public StoreTests()
    {
        _store = new CharacterStore(_dir);
        _store.EnsureCreated();
    }

    public void Dispose()
    {
        try { Directory.Delete(_dir, true); } catch { }
    }

    string ChapterFile(int n) => Path.Combine(_dir, "stories", "forever", "test-hero", $"{n:000}.md");
    string HistoryDir => Path.Combine(_dir, "stories", "forever", ".history");
    int HistoryCount => Directory.Exists(HistoryDir) ? Directory.GetFiles(HistoryDir).Length : 0;

    [Fact]
    public void Number_right_after_the_last_chapter_makes_that_chapter()
    {
        Assert.Equal(1, _store.SaveChapter(G, _hero, "### One\n\nFirst.", null));
        Assert.Equal(2, _store.SaveChapter(G, _hero, "### Two\n\nSecond.", null));
        Assert.Equal(3, _store.SaveChapter(G, _hero, "### Three\n\nThird.", 3));
        Assert.True(File.Exists(ChapterFile(3)));
        Assert.Equal("### Three\n\nThird.\n", File.ReadAllText(ChapterFile(3)));
        Assert.Equal(new[] { 1, 2, 3 }, _store.Chapters(G, _hero).Select(c => c.Number));
    }

    [Fact]
    public void First_chapter_of_an_empty_story_can_be_asked_for_as_number_one()
    {
        Assert.Equal(1, _store.SaveChapter(G, _hero, "### One\n\nFirst.", 1));
        Assert.Single(_store.Chapters(G, _hero));
    }

    [Fact]
    public void Retry_with_the_same_number_replaces_instead_of_adding_a_copy()
    {
        _store.SaveChapter(G, _hero, "### One\n\nFirst.", null);
        Assert.Equal(2, _store.SaveChapter(G, _hero, "### Two\n\nSecond.", 2));
        Assert.Equal(2, _store.SaveChapter(G, _hero, "### Two\n\nSecond.", 2));
        Assert.Equal(2, _store.Chapters(G, _hero).Count);
        Assert.Equal(0, HistoryCount);
    }

    [Theory]
    [InlineData(4)]
    [InlineData(9)]
    [InlineData(0)]
    [InlineData(-1)]
    public void Numbers_that_are_not_an_existing_or_the_next_chapter_are_refused(int number)
    {
        _store.SaveChapter(G, _hero, "### One\n\nFirst.", null);
        _store.SaveChapter(G, _hero, "### Two\n\nSecond.", null);
        Assert.ThrowsAny<ArgumentException>(() => _store.SaveChapter(G, _hero, "### Bad\n\nNo.", number));
        Assert.Equal(new[] { 1, 2 }, _store.Chapters(G, _hero).Select(c => c.Number));
        if (number >= 1) Assert.False(File.Exists(ChapterFile(number)));
    }

    [Fact]
    public void Gap_in_an_empty_story_is_refused()
    {
        Assert.ThrowsAny<ArgumentException>(() => _store.SaveChapter(G, _hero, "### Two\n\nNo.", 2));
        Assert.Empty(_store.Chapters(G, _hero));
    }

    [Fact]
    public void Unchanged_text_leaves_the_file_alone_and_makes_no_history_copy()
    {
        _store.SaveChapter(G, _hero, "### One\n\nFirst line.\nSecond line.", null);
        var old = new DateTime(2020, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        File.SetLastWriteTimeUtc(ChapterFile(1), old);

        Assert.Equal(1, _store.SaveChapter(G, _hero, "\r\n  ### One\r\n\r\nFirst line.\r\nSecond line.  \r\n\r\n", 1));

        Assert.Equal(0, HistoryCount);
        Assert.Equal(old, File.GetLastWriteTimeUtc(ChapterFile(1)));
        Assert.Equal("### One\n\nFirst line.\nSecond line.\n", File.ReadAllText(ChapterFile(1)));
    }

    [Fact]
    public void Changed_text_is_saved_with_a_history_copy()
    {
        _store.SaveChapter(G, _hero, "### One\n\nOld text.", null);
        Assert.Equal(1, _store.SaveChapter(G, _hero, "### One\n\nNew text.", 1));
        Assert.Equal("### One\n\nNew text.\n", File.ReadAllText(ChapterFile(1)));
        Assert.Equal(1, HistoryCount);
        Assert.Contains("Old text.", File.ReadAllText(Directory.GetFiles(HistoryDir)[0]));
    }

    [Fact]
    public void Saving_without_a_number_still_adds_after_the_last()
    {
        _store.SaveChapter(G, _hero, "### One\n\nFirst.", null);
        _store.SaveChapter(G, _hero, "### Two\n\nSecond.", 2);
        Assert.Equal(3, _store.SaveChapter(G, _hero, "### Three\n\nThird.", null));
        Assert.Equal(3, _store.Chapters(G, _hero).Count);
    }
}
