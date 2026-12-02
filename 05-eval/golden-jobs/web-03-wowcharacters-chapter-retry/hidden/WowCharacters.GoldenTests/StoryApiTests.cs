using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Xunit;

namespace WowCharacters.GoldenTests;

/// <summary>The same rules through the caller: POST /api/{game}/story in Program.cs.</summary>
public class StoryApiTests : IDisposable
{
    // A made-up test value, only for this test host
    const string StoryKey = "golden-test-story-key-0123456789abcdef";
    readonly string _dir = Path.Combine(Path.GetTempPath(), "wowchar-golden-api-" + Guid.NewGuid().ToString("N"));
    readonly WebApplicationFactory<Program> _factory;
    readonly HttpClient _client;

    public StoryApiTests()
    {
        Directory.CreateDirectory(_dir);
        File.WriteAllText(Path.Combine(_dir, "characters.json"), """
            { "characters": [
              { "game": "forever", "name": "retry-hero" },
              { "game": "forever", "name": "gap-hero" },
              { "game": "forever", "name": "zero-hero" },
              { "game": "forever", "name": "append-hero" },
              { "game": "forever", "name": "same-hero" },
              { "game": "forever", "name": "first-hero" }
            ] }
            """);
        // The app reads these before the host is built, and the machine may have real values set: the test's own
        // values win in this process, and no Armory keys means no calls to Blizzard.
        Environment.SetEnvironmentVariable("DataDir", _dir);
        Environment.SetEnvironmentVariable("STORY_TOKEN", StoryKey);
        Environment.SetEnvironmentVariable("BLIZZARD_CLIENT_ID", null);
        Environment.SetEnvironmentVariable("BLIZZARD_CLIENT_SECRET", null);
        Environment.SetEnvironmentVariable("PathBase", null);
        _factory = new WebApplicationFactory<Program>().WithWebHostBuilder(b =>
        {
            b.UseSetting("DataDir", _dir);
            b.UseSetting("STORY_TOKEN", StoryKey);
        });
        _client = _factory.CreateClient();
    }

    public void Dispose()
    {
        _client.Dispose();
        _factory.Dispose();
        try { Directory.Delete(_dir, true); } catch { }
    }

    async Task<(HttpStatusCode Status, JsonElement Body)> Post(string key, string markdown, int? chapter)
    {
        using var request = new HttpRequestMessage(HttpMethod.Post, $"/api/forever/story?c={key}")
        {
            Content = JsonContent.Create(chapter is null ? (object)new { markdown } : new { markdown, chapter }),
        };
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", StoryKey);
        using var response = await _client.SendAsync(request);
        var text = await response.Content.ReadAsStringAsync();
        var body = text.Length > 0 ? JsonDocument.Parse(text).RootElement.Clone() : default;
        return (response.StatusCode, body);
    }

    async Task<JsonElement> Chapter(string key, int n)
    {
        using var response = await _client.GetAsync($"/api/forever/chapter?c={key}&n={n}");
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);
        return JsonDocument.Parse(await response.Content.ReadAsStringAsync()).RootElement.Clone();
    }

    string Dir(string key) => Path.Combine(_dir, "stories", "forever", key);
    string HistoryDir => Path.Combine(_dir, "stories", "forever", ".history");
    int ChapterCount(string key) => Directory.Exists(Dir(key)) ? Directory.GetFiles(Dir(key), "*.md").Length : 0;
    int HistoryCount(string key) => Directory.Exists(HistoryDir) ? Directory.GetFiles(HistoryDir, key + "-*").Length : 0;

    [Fact]
    public async Task Api_new_chapter_with_the_next_number_is_saved_and_a_retry_adds_no_copy()
    {
        Assert.Equal(HttpStatusCode.OK, (await Post("retry-hero", "### One\n\nFirst.", null)).Status);
        Assert.Equal(HttpStatusCode.OK, (await Post("retry-hero", "### Two\n\nSecond.", null)).Status);

        var first = await Post("retry-hero", "### Three\n\nThird.", 3);
        Assert.Equal(HttpStatusCode.OK, first.Status);
        Assert.Equal(3, first.Body.GetProperty("chapter").GetInt32());
        Assert.Equal("retry-hero", first.Body.GetProperty("key").GetString());

        var retry = await Post("retry-hero", "### Three\n\nThird.", 3);
        Assert.Equal(HttpStatusCode.OK, retry.Status);
        Assert.Equal(3, retry.Body.GetProperty("chapter").GetInt32());

        Assert.Equal(3, ChapterCount("retry-hero"));
        Assert.Equal(0, HistoryCount("retry-hero"));
        var shown = await Chapter("retry-hero", 3);
        Assert.Equal("Three", shown.GetProperty("title").GetString());
        Assert.Equal(3, shown.GetProperty("count").GetInt32());
    }

    [Fact]
    public async Task Api_first_chapter_can_be_posted_as_number_one()
    {
        var r = await Post("first-hero", "### One\n\nFirst.", 1);
        Assert.Equal(HttpStatusCode.OK, r.Status);
        Assert.Equal(1, r.Body.GetProperty("chapter").GetInt32());
        Assert.Equal(1, ChapterCount("first-hero"));
    }

    [Fact]
    public async Task Api_number_further_ahead_is_refused_with_400()
    {
        await Post("gap-hero", "### One\n\nFirst.", null);
        await Post("gap-hero", "### Two\n\nSecond.", null);

        var r = await Post("gap-hero", "### Nine\n\nNo.", 9);
        Assert.Equal(HttpStatusCode.BadRequest, r.Status);
        Assert.Equal("There is no chapter 9.", r.Body.GetProperty("error").GetString());
        Assert.Equal(2, ChapterCount("gap-hero"));

        var r4 = await Post("gap-hero", "### Four\n\nNo.", 4);
        Assert.Equal(HttpStatusCode.BadRequest, r4.Status);
        Assert.Equal("There is no chapter 4.", r4.Body.GetProperty("error").GetString());
        Assert.Equal(2, ChapterCount("gap-hero"));
    }

    [Fact]
    public async Task Api_zero_and_negative_numbers_are_refused_with_400()
    {
        await Post("zero-hero", "### One\n\nFirst.", null);
        foreach (var n in new[] { 0, -2 })
        {
            var r = await Post("zero-hero", "### Bad\n\nNo.", n);
            Assert.Equal(HttpStatusCode.BadRequest, r.Status);
            Assert.Equal($"There is no chapter {n}.", r.Body.GetProperty("error").GetString());
        }
        Assert.Equal(1, ChapterCount("zero-hero"));
    }

    [Fact]
    public async Task Api_without_a_number_and_with_an_existing_number_work_as_before()
    {
        Assert.Equal(1, (await Post("append-hero", "### One\n\nFirst.", null)).Body.GetProperty("chapter").GetInt32());
        Assert.Equal(2, (await Post("append-hero", "### Two\n\nSecond.", null)).Body.GetProperty("chapter").GetInt32());
        var replaced = await Post("append-hero", "### One\n\nFirst, told better.", 1);
        Assert.Equal(HttpStatusCode.OK, replaced.Status);
        Assert.Equal(1, replaced.Body.GetProperty("chapter").GetInt32());
        Assert.Equal(2, ChapterCount("append-hero"));
        Assert.Equal(1, HistoryCount("append-hero"));
        Assert.Contains("told better", (await Chapter("append-hero", 1)).GetProperty("html").GetString());
    }

    [Fact]
    public async Task Api_replacing_with_the_same_text_makes_no_history_copy()
    {
        await Post("same-hero", "### One\n\nThe same words.", null);
        var r = await Post("same-hero", "### One\r\n\r\nThe same words.\r\n\r\n", 1);
        Assert.Equal(HttpStatusCode.OK, r.Status);
        Assert.Equal(1, r.Body.GetProperty("chapter").GetInt32());
        Assert.Equal(0, HistoryCount("same-hero"));
    }
}
