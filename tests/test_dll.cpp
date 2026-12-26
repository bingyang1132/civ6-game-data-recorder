// Offline test of GameDataRecorder.dll's own logic. The plugin source is compiled into this program with
// GDR_TEST, so the "Documents" folder comes from the environment variable GDR_TEST_DOCUMENTS
// (a folder under tests\out, set by main); the real Documents folder is never touched. The loader API and the
// Lua stack are faked.
#include "../src/GameDataRecorder.cpp"
#include <stdarg.h>
#include <stdio.h>
#include <map>
#include <string>
#include <vector>

static int g_fail = 0, g_count = 0;
static void Check(bool ok, const char* name) {
    ++g_count;
    printf("%s  %s\n", ok ? "PASS" : "FAIL", name);
    if (!ok) ++g_fail;
}

// ---- fake Lua: a state holds one argument, one result and its globals ----
struct FakeState {
    int argType = -1;                 // -1 = no argument
    std::string arg;
    int result = -1;
    std::map<std::string, std::map<std::string, LuaMethodFunc>> globals;
    std::string open;                 // table being filled
    int depth = 0;
};
static std::vector<std::string> g_log;
static ScriptGlobalsFn g_uiFn = nullptr;
static int g_raised = 0;
static std::vector<std::string> g_missing;

static void F_Log(const char* f, ...) {
    char b[2048];
    va_list a; va_start(a, f); vsnprintf(b, sizeof(b), f, a); va_end(a);
    g_log.push_back(b);
}
static void F_ForUI(ScriptGlobalsFn fn) { g_uiFn = fn; }
static void F_NewTable(void* L, const char* name, int, int) {
    auto s = static_cast<FakeState*>(L); s->globals[name]; s->open = name; ++s->depth;
}
static void F_Field(void* L, int, const char* field, void* fn, const char*) {
    auto s = static_cast<FakeState*>(L); s->globals[s->open][field] = reinterpret_cast<LuaMethodFunc>(fn);
}
static void F_Pop(void* L, int n) { static_cast<FakeState*>(L)->depth -= n; }
static int F_Type(void* L, int i) { return i == 1 ? static_cast<FakeState*>(L)->argType : -1; }
static const char* F_Check(void* L, int, unsigned __int64* n) {
    auto s = static_cast<FakeState*>(L);
    if (s->argType != 4) { ++g_raised; return nullptr; }     // the real one raises a Lua error here
    *n = s->arg.size();
    return s->arg.c_str();
}
static void F_Bool(void* L, bool v) { static_cast<FakeState*>(L)->result = v ? 1 : 0; }

static void* Query(const char* name) {
    for (auto& m : g_missing) if (m == name) return nullptr;
    static const std::map<std::string, void*> t = {
        {"Log", (void*)&F_Log}, {"RegisterGameCoreScriptForUI", (void*)&F_ForUI},
        {"LuaNewGlobalTable", (void*)&F_NewTable}, {"LuaPushCFunctionField", (void*)&F_Field}, {"LuaPop", (void*)&F_Pop},
        {"LuaType", (void*)&F_Type}, {"LuaCheckLString", (void*)&F_Check}, {"LuaPushBoolean", (void*)&F_Bool}};
    auto it = t.find(name);
    return it == t.end() ? nullptr : it->second;
}

static bool Call(FakeState& s, const char* fn, int type, const std::string& arg = "") {
    s.argType = type; s.arg = arg; s.result = -1;
    const int n = s.globals["GameDataFile"][fn](&s);
    if (n != 1 || s.result < 0) { Check(false, "function returned exactly one boolean"); return false; }
    return s.result == 1;
}
static std::string ReadAll(const std::wstring& p) {
    HANDLE h = CreateFileW(p.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
    if (h == INVALID_HANDLE_VALUE) return "<cannot open>";
    std::string s(1 << 20, '\0'); DWORD n = 0;
    ReadFile(h, &s[0], static_cast<DWORD>(s.size()), &n, nullptr); CloseHandle(h); s.resize(n); return s;
}
static int CountFiles(const std::wstring& dir) {
    WIN32_FIND_DATAW d; int n = 0;
    HANDLE h = FindFirstFileW((dir + L"\\*").c_str(), &d);
    if (h == INVALID_HANDLE_VALUE) return 0;
    do { if (!(d.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) ++n; } while (FindNextFileW(h, &d));
    FindClose(h); return n;
}
static bool Logged(const char* what) {
    for (auto& l : g_log) if (l.find(what) != std::string::npos) return true;
    return false;
}

// usage: test_dll.exe <empty folder> <viewer page> <shipped DLL>   (run by tests/run_tests.ps1)
int wmain(int argc, wchar_t** argv) {
    if (argc != 4) { puts("usage: test_dll.exe <empty folder> <viewer page> <shipped DLL>"); return 2; }
    const std::wstring docs = argv[1];
    const std::wstring dir = docs + L"\\My Games\\Sid Meier's Civilization VI\\GameDataLogs";
    HookContext ctx{sizeof(HookContext), CIV6_HOOK_API_VERSION, &Query};

    HookContext old = ctx; old.apiVersion = 99;
    Check(OnLoad(&old) == 0 && OnLoad(nullptr) == 0, "incompatible loader: refuses to load");
    // HookAPI_Resolve caches its table on first use, so a missing entry is tested on the table.
    Check(OnLoad(&ctx) == 1 && g_uiFn != nullptr && Logged("1.2.0 loaded"), "loads and registers for the UI environments");
    auto keep = g_api->LuaType; g_api->LuaType = nullptr;
    Check(OnLoad(&ctx) == 0 && Logged("NOT active"), "a missing loader function: not active, says so");
    g_api->LuaType = keep;

    FakeState a, b;
    g_uiFn(nullptr);
    g_uiFn(&a); g_uiFn(&b);
    Check(a.globals["GameDataFile"].size() == 2 && b.globals["GameDataFile"].size() == 2 && a.depth == 0 && b.depth == 0,
          "table with Open and Write on two Lua states, stack balanced");
    int regs = 0; for (auto& l : g_log) if (l.find("registered for the first UI") != std::string::npos) ++regs;
    Check(regs == 1, "registration logged once");

    Check(!Call(a, "Write", 4, "x"), "Write before Open: false");
    SetEnvironmentVariableW(L"GDR_TEST_DOCUMENTS", nullptr);
    Check(!Call(a, "Open", 4, "GameData_1") && Logged("no Documents folder"), "no Documents folder: false");
    SetEnvironmentVariableW(L"GDR_TEST_DOCUMENTS", docs.c_str());

    const std::string bad[] = {"", "..", "..\\x", "../x", "a/b", "a\\b", "C:x", "C:\\x", "a.log", "a b", "x*", "x:stream",
                               std::string("ok\0bad", 6), "\xE4\xB8\xAD", std::string(65, 'a')};
    bool any = false;
    for (auto& n : bad) any = Call(a, "Open", 4, n) || any;
    Check(!any, "bad names (empty, traversal, drive, dot, space, stream, NUL, non-ASCII, 65 characters): false");
    any = false;
    for (int t : {-1, 0, 1, 2, 3, 5, 6, 7}) any = Call(a, "Open", t, "GameData_1") || Call(a, "Write", t, "x") || any;
    Check(!any && g_raised == 0, "non-string arguments: false, no Lua error raised");
    Check(CountFiles(dir) == 0 && CountFiles(docs) == 0, "no file was created by any of these");
    Check(Call(a, "Open", 4, std::string(64, 'a')), "64-character name: true");

    const std::wstring f1 = dir + L"\\GameData_-593445348.log", f2 = dir + L"\\GameData_2.log";
    Check(Call(a, "Open", 4, "GameData_-593445348") && Logged("Open: writing to"), "Open creates the folders and the file");
    const std::string zh = "BLOG,LBL,1,\xE6\x9D\xA5\xE8\x87\xAA\xE5\xAE\xAB\xE6\xAE\xBF,D";
    Check(Call(a, "Write", 4, "first") && Call(b, "Write", 4, zh), "Write from both Lua states");
    Check(ReadAll(f1) == "first\n" + zh + "\n", "bytes are on disk while the file is still open; UTF-8 unchanged, LF, no BOM");
    Check(CopyFileW(f1.c_str(), (docs + L"\\copy.log").c_str(), FALSE) != 0, "the open file can be copied");

    Check(Call(a, "Open", 4, "GameData_2") && Call(a, "Write", 4, "other") && ReadAll(f2) == "other\n" &&
          ReadAll(f1) == "first\n" + zh + "\n", "Open of another name switches files");
    Check(Call(a, "Open", 4, "GameData_-593445348") && Call(a, "Write", 4, "again") &&
          ReadAll(f1) == "first\n" + zh + "\nagain\n", "reopening appends");
    Check(!Call(a, "Open", 4, "../x") && !Call(a, "Write", 4, "lost") && ReadAll(f1) == "first\n" + zh + "\nagain\n",
          "after a failed Open nothing is written to the old file");

    HANDLE h = CreateFileW(f2.c_str(), FILE_APPEND_DATA, 7, nullptr, OPEN_EXISTING, 0, nullptr); DWORD n;
    WriteFile(h, "half a li", 9, &n, nullptr); CloseHandle(h);
    Check(Call(a, "Open", 4, "GameData_2") && Call(a, "Write", 4, "next") && ReadAll(f2) == "other\nhalf a li\nnext\n",
          "a line cut off by a crash is ended before new lines");

    OnUnload();
    Check(!Call(a, "Write", 4, "x"), "Write after unload: false");
    Check(OnLoad(&ctx) == 1 && Call(a, "Open", 4, "GameData_2") && Call(a, "Write", 4, "end") &&
          ReadAll(f2) == "other\nhalf a li\nnext\nend\n", "load again: appends");

    // a write that fails: replace the handle with a read-only one
    CloseHandle(g_file);
    g_file = CreateFileW(f2.c_str(), GENERIC_READ, 7, nullptr, OPEN_EXISTING, 0, nullptr);
    Check(!Call(a, "Write", 4, "x") && !Call(a, "Write", 4, "x") && Logged("Write FAILED"), "a failing write: false");
    int w = 0; for (auto& l : g_log) if (l.find("Write FAILED") != std::string::npos) ++w;
    Check(w == 1, "write failure logged once");
    OnUnload();

    // ---- the viewer page ----
    const std::wstring html = dir + L"\\\u67E5\u770B\u6570\u636E.html";
    const std::string source = ReadAll(argv[2]);          // viewer\查看数据.html of the repository
    const char* page = nullptr; DWORD size = 0;
    Check(source.size() > 50000 && ViewerPage(&page, &size) && std::string(page, size) == source, "embedded viewer: same bytes as viewer\\*.html");
    Check(ReadAll(html) == source && Logged("viewer: written to"), "viewer is written next to the logs");
    FILETIME t1{}, t2{}; WIN32_FILE_ATTRIBUTE_DATA d1{};
    const FILETIME old1{1, 30000000}; HANDLE hf = CreateFileW(html.c_str(), FILE_WRITE_ATTRIBUTES, 7, nullptr, OPEN_EXISTING, 0, nullptr);
    SetFileTime(hf, nullptr, nullptr, &old1); CloseHandle(hf);
    GetFileAttributesExW(html.c_str(), GetFileExInfoStandard, &d1); t1 = d1.ftLastWriteTime;
    g_viewerLogged = false;
    Call(a, "Open", 4, "GameData_2"); GetFileAttributesExW(html.c_str(), GetFileExInfoStandard, &d1); t2 = d1.ftLastWriteTime;
    Check(CompareFileTime(&t1, &t2) == 0 && Logged("is up to date"), "same viewer: not written again");
    auto put = [](const std::wstring& p, const std::string& t) {
        HANDLE f = CreateFileW(p.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, 0, nullptr); DWORD w2;
        WriteFile(f, t.data(), static_cast<DWORD>(t.size()), &w2, nullptr); CloseHandle(f);
    };
    put(html, source + "<!-- longer, from another version -->");
    Check(Call(a, "Open", 4, "GameData_2") && ReadAll(html) == source, "another version of the page is replaced");
    put(html, "short");
    SetFileAttributesW(html.c_str(), FILE_ATTRIBUTE_READONLY); g_viewerLogged = false;
    Check(Call(a, "Open", 4, "GameData_2") && Call(a, "Write", 4, "still") && Logged("viewer not written: Windows error 5"),
          "viewer cannot be written: Open and Write still work, reason logged");
    SetFileAttributesW(html.c_str(), FILE_ATTRIBUTE_NORMAL);
    DeleteFileW(html.c_str());
    Check(Call(a, "Open", 4, "GameData_2") && ReadAll(html) == source, "a deleted page comes back");
    OnUnload();
    {   // the shipped DLL, opened as data only: the same page
        HMODULE dll = LoadLibraryExW(argv[3], nullptr, LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE);
        const HMODULE self = g_module; g_module = dll;
        page = nullptr; size = 0;
        Check(dll && ViewerPage(&page, &size) && std::string(page, size) == source, "shipped DLL: embedded viewer has the same bytes as the source file");
        g_module = self; if (dll) FreeLibrary(dll);
    }

    SetFileAttributesW(f2.c_str(), FILE_ATTRIBUTE_READONLY);
    Check(!Call(a, "Open", 4, "GameData_2") && Logged("cannot open the file, Windows error 5"), "read-only file: Open false, reason logged");
    SetFileAttributesW(f2.c_str(), FILE_ATTRIBUTE_NORMAL);
    OnUnload();

    puts("--- loader log lines ---");
    for (auto& l : g_log) puts(l.c_str());
    printf("%d checks, %d failed\n", g_count, g_fail);
    return g_fail ? 1 : 0;
}
