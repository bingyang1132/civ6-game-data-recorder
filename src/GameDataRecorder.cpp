// GameDataRecorder - lets the Game Data Recorder UI script write its own log file (Civ6 Lua has no file I/O).
//
// It adds one global table to the in-game UI Lua environments (HookAPI::RegisterGameCoreScriptForUI, called
// by the loader for every UI context, so the table is set on each lua_State it is given):
//     GameDataFile.Open(name)  -> true / false   open <Documents>\My Games\Sid Meier's Civilization VI\
//                                                  GameDataLogs\<name>.log for appending
//     GameDataFile.Write(line) -> true / false   append line + "\n"
// After a successful Open it also writes the data viewer next to the log files, as GameDataLogs\查看数据.html, so that
// players find it there. The page is a resource of this DLL (build\viewer.rc). Lua has no say in either path.
// The folder is chosen here and cannot be changed from Lua: a name may only contain A-Z a-z 0-9 _ - .
// It only uses functions that the loader provides and changes nothing in the game, so it does not depend on the game version.
// Diagnostics go to the loader's log (<Logs>\Civ6DllLoader_Loader.log), lines with [GameDataRecorder].
#ifndef CIV6_PLUGIN_GAMECORE
#define CIV6_PLUGIN_GAMECORE
#endif
#include "HookAPI.h"

#include <knownfolders.h>
#include <objbase.h>
#include <shlobj_core.h>
#include <string>

static const char* const kPlugin  = "GameDataRecorder";
static const char* const kVersion = "1.2.0";
static const int    kLuaString   = 4;         // lua_type code of a string (Lua 5.1 and Havok Script)
static const size_t kMaxName     = 64;
static const size_t kMaxLine     = 16u << 20; // far above any real line
static const int    kMaxOpenLogs = 40;        // diagnostic lines about Open per game session
static const int    kViewerResource = 101;    // the number in build\viewer.rc

static HookAPI* g_api = nullptr;
static HMODULE g_module = nullptr;           // this DLL, which holds the viewer page

// Shared state, guarded by g_lock.
static SRWLOCK g_lock = SRWLOCK_INIT;
static HANDLE  g_file = INVALID_HANDLE_VALUE;
static int     g_contexts = 0;        // UI Lua environments that got the table
static int     g_openLogs = 0;
static bool    g_writeErrorLogged = false;
static bool    g_viewerLogged = false;  // one line about the viewer page per game session

struct Guard {
    Guard()  { AcquireSRWLockExclusive(&g_lock); }
    ~Guard() { ReleaseSRWLockExclusive(&g_lock); }
    Guard(const Guard&) = delete;
    Guard& operator=(const Guard&) = delete;
};

// ---- files ----
static bool DocumentsFolder(std::wstring* out) {
#ifdef GDR_TEST
    // Test builds only (never defined by build.ps1): the tests must not touch the real Documents folder.
    wchar_t test[MAX_PATH * 2];
    const DWORD n = GetEnvironmentVariableW(L"GDR_TEST_DOCUMENTS", test, static_cast<DWORD>(_countof(test)));
    if (n == 0 || n >= _countof(test)) return false;
    *out = test;
    return true;
#else
    PWSTR path = nullptr;
    const HRESULT hr = SHGetKnownFolderPath(FOLDERID_Documents, KF_FLAG_DEFAULT, nullptr, &path);
    bool ok = false;
    if (SUCCEEDED(hr) && path) {
        try { *out = path; ok = true; } catch (...) {}
    }
    CoTaskMemFree(path);
    return ok;
#endif
}

static bool EnsureFolder(const std::wstring& path) {
    if (CreateDirectoryW(path.c_str(), nullptr)) return true;
    const DWORD attr = GetFileAttributesW(path.c_str());   // it may exist already
    return attr != INVALID_FILE_ATTRIBUTES && (attr & FILE_ATTRIBUTE_DIRECTORY);
}

static bool ValidName(const char* s, size_t len) {
    if (!s || len == 0 || len > kMaxName) return false;
    for (size_t i = 0; i < len; ++i) {
        const char c = s[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-'))
            return false;
    }
    return true;
}

static void CloseFile() {
    if (g_file != INVALID_HANDLE_VALUE) CloseHandle(g_file);
    g_file = INVALID_HANDLE_VALUE;
}

static bool WriteAll(HANDLE file, const char* data, size_t len) {
    DWORD written = 0;
    // No buffering in this process: once WriteFile returns the data is with Windows and survives a game crash.
    return WriteFile(file, data, static_cast<DWORD>(len), &written, nullptr) && written == len;
}

// A crash or a full disk can leave half a line at the end of the file: finish it, so that the next record
// starts on its own line.
static bool EndLastLine(HANDLE file) {
    LARGE_INTEGER size;
    if (!GetFileSizeEx(file, &size)) return false;
    if (size.QuadPart == 0) return true;
    LARGE_INTEGER pos;
    pos.QuadPart = size.QuadPart - 1;
    char last = 0;
    DWORD got = 0;
    if (!SetFilePointerEx(file, pos, nullptr, FILE_BEGIN) || !ReadFile(file, &last, 1, &got, nullptr) || got != 1)
        return false;
    return last == '\n' || WriteAll(file, "\n", 1);
}

static std::string Utf8(const std::wstring& w) {
    char out[1024] = "?";
    if (!WideCharToMultiByte(CP_UTF8, 0, w.c_str(), -1, out, sizeof(out), nullptr, nullptr)) strcpy_s(out, "?");
    return out;
}

static void LogOpen(bool ok, const char* step, const std::wstring& path, DWORD error) {
    if (g_openLogs >= kMaxOpenLogs) return;
    ++g_openLogs;
    if (ok)
        g_api->Log("[%s] Open: writing to %s (table is in %d UI environments)", kPlugin, Utf8(path).c_str(), g_contexts);
    else
        g_api->Log("[%s] Open FAILED: %s, Windows error %lu, path %s; the script falls back to Lua.log", kPlugin, step,
                   error, Utf8(path).c_str());
}

// ---- the data viewer next to the log files ----
static bool ReadFileAll(const std::wstring& path, std::string* out) {
    HANDLE h = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER size;
    bool ok = GetFileSizeEx(h, &size) && size.QuadPart <= (16 << 20);
    if (ok) {
        try { out->resize(static_cast<size_t>(size.QuadPart)); } catch (...) { ok = false; }
    }
    DWORD got = 0;
    ok = ok && (out->empty() || (ReadFile(h, &(*out)[0], static_cast<DWORD>(out->size()), &got, nullptr) && got == out->size()));
    CloseHandle(h);
    return ok;
}

// 10 = RT_RCDATA, which has no wide-character form without UNICODE.
static bool ViewerPage(const char** data, DWORD* size) {
    const HRSRC r = FindResourceW(g_module, MAKEINTRESOURCEW(kViewerResource), MAKEINTRESOURCEW(10));
    const HGLOBAL h = r ? LoadResource(g_module, r) : nullptr;
    *data = h ? static_cast<const char*>(LockResource(h)) : nullptr;
    *size = r ? SizeofResource(g_module, r) : 0;
    return *data && *size;
}

// Only writes when the file is missing or different. A failure only writes a line to the loader's log.
static void WriteViewer(const std::wstring& logFolder) {
    const std::wstring to = logFolder + L"\\\u67E5\u770B\u6570\u636E.html";   // 查看数据.html
    const char* page = nullptr;
    DWORD size = 0;
    std::string have;
    if (!ViewerPage(&page, &size)) {
        if (!g_viewerLogged) g_api->Log("[%s] viewer not written: the page is missing in the DLL", kPlugin);
    } else if (ReadFileAll(to, &have) && have.size() == size && memcmp(have.data(), page, size) == 0) {
        if (!g_viewerLogged) g_api->Log("[%s] viewer: %s is up to date", kPlugin, Utf8(to).c_str());
    } else {
        HANDLE h = CreateFileW(to.c_str(), GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                               CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
        const bool ok = h != INVALID_HANDLE_VALUE && WriteAll(h, page, size);
        const DWORD error = ok ? 0 : GetLastError();
        if (h != INVALID_HANDLE_VALUE) CloseHandle(h);
        if (g_viewerLogged) {
        } else if (ok) {
            g_api->Log("[%s] viewer: written to %s", kPlugin, Utf8(to).c_str());
        } else {
            g_api->Log("[%s] viewer not written: Windows error %lu, path %s", kPlugin, error, Utf8(to).c_str());
        }
    }
    g_viewerLogged = true;
}

static bool OpenLog(const char* name, size_t len) {
    CloseFile();
    g_writeErrorLogged = false;
    if (!ValidName(name, len)) {
        LogOpen(false, "bad file name", L"-", 0);
        return false;
    }
    std::wstring path;
    if (!DocumentsFolder(&path)) {
        LogOpen(false, "no Documents folder", L"-", GetLastError());
        return false;
    }
    for (const wchar_t* part : {L"\\My Games", L"\\Sid Meier's Civilization VI", L"\\GameDataLogs"}) {
        path += part;
        if (!EnsureFolder(path)) {
            LogOpen(false, "cannot create the folder", path, GetLastError());
            return false;
        }
    }
    const std::wstring folder = path;
    path += L'\\';
    path.append(name, name + len);   // ASCII only, checked above
    path += L".log";
    // Append-only writes. Others may read, copy, rename or delete the file while the game runs.
    g_file = CreateFileW(path.c_str(), GENERIC_READ | FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                         nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (g_file == INVALID_HANDLE_VALUE) {
        LogOpen(false, "cannot open the file", path, GetLastError());
        return false;
    }
    if (!EndLastLine(g_file)) {
        const DWORD error = GetLastError();
        CloseFile();
        LogOpen(false, "cannot read or write the file", path, error);
        return false;
    }
    LogOpen(true, "", path, 0);
    try { WriteViewer(folder); } catch (...) {}   // never affects logging
    return true;
}

static bool WriteLine(const char* text, size_t len) {
    if (g_file == INVALID_HANDLE_VALUE || !text || len > kMaxLine) return false;
    static std::string line;      // reused, so one write per line without a new allocation each time
    line.assign(text, len);
    line += '\n';
    if (WriteAll(g_file, line.data(), line.size())) return true;
    if (!g_writeErrorLogged) {
        g_writeErrorLogged = true;
        g_api->Log("[%s] Write FAILED: Windows error %lu; the script falls back to Lua.log", kPlugin, GetLastError());
    }
    return false;
}

// ---- Lua side ----
// Wrong argument types return false. LuaCheckLString raises a Lua error (longjmp) for a non-string, so the
// type is tested first and no lock or C++ object is alive around it. A number is refused as well.
template <bool (*Fn)(const char*, size_t)>
static int __fastcall LuaCall(void* L) {
    const char* text = nullptr;
    unsigned __int64 len = 0;
    if (g_api->LuaType(L, 1) == kLuaString) text = g_api->LuaCheckLString(L, 1, &len);
    bool ok = false;
    if (text) {
        try {
            Guard guard;
            ok = Fn(text, static_cast<size_t>(len));
        } catch (...) {
            ok = false;           // out of memory; nothing may leave this function
        }
    }
    g_api->LuaPushBoolean(L, ok);
    return 1;
}

static void RegisterForUI(void* L) {
    if (!L) return;
    g_api->LuaNewGlobalTable(L, "GameDataFile", 0, 2);
    g_api->LuaPushCFunctionField(L, -1, "Open", reinterpret_cast<void*>(&LuaCall<OpenLog>), "GameDataFile_Open");
    g_api->LuaPushCFunctionField(L, -1, "Write", reinterpret_cast<void*>(&LuaCall<WriteLine>), "GameDataFile_Write");
    g_api->LuaPop(L, 1);
    int count;
    {
        Guard guard;
        count = ++g_contexts;
    }
    if (count == 1) g_api->Log("[%s] GameDataFile registered for the first UI Lua environment", kPlugin);
}

// ---- plugin entry points ----
extern "C" __declspec(dllexport) int OnLoad(HookContext* ctx) {
    if (!HookContext_IsCompatible(ctx)) return 0;
    g_api = HookAPI_Resolve(ctx);
    if (!HookAPI_RequireAll(g_api, &HookAPI::Log)) return 0;
    if (!HookAPI_RequireAll(g_api, &HookAPI::RegisterGameCoreScriptForUI, &HookAPI::LuaNewGlobalTable,
                            &HookAPI::LuaPushCFunctionField, &HookAPI::LuaPop, &HookAPI::LuaType,
                            &HookAPI::LuaCheckLString, &HookAPI::LuaPushBoolean)) {
        g_api->Log("[%s] %s NOT active - this Civ6DllLoader lacks a needed function; the script uses Lua.log", kPlugin, kVersion);
        return 0;
    }
    g_api->RegisterGameCoreScriptForUI(&RegisterForUI);
    g_api->Log("[%s] %s loaded, waiting for the UI Lua environments", kPlugin, kVersion);
    return 1;
}

extern "C" __declspec(dllexport) void OnUnload() {
    Guard guard;
    CloseFile();
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_module = module;
        DisableThreadLibraryCalls(module);
    }
    return TRUE;
}
