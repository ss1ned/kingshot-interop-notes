/* Standalone simulator executable. Only the generated local test world is opened. */
#include <Python.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "GuestWorld.h"

static void check_status(PyStatus status) {
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);
}

static void add_path(PyConfig *config, const char *name) {
    wchar_t *path = Py_DecodeLocale(name, NULL);
    if (!path) exit(2);
    check_status(PyWideStringList_Append(&config->module_search_paths, path));
    PyMem_RawFree(path);
}

static int emit(FILE *file, const unsigned char *p, size_t n, unsigned count) {
    if (!p || !n) return 0;
    size_t pos = 0;
    unsigned frames = 0;
    while (pos + 2 <= n) {
        size_t size = (size_t)p[pos] * 256 + p[pos+1];
        if (!size || size > n - pos - 2) return 0;
        pos += size + 2;
        ++frames;
    }
    return pos == n && frames == count && fwrite(p, 1, n, file) == n;
}

int main(int argc, char **argv) {
    if (argc != 8 && argc != 9 && argc != 10) return 2;
    fprintf(stderr, "Starting isolated CPython on simulator\n");
    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    check_status(Py_PreInitialize(&pre));
    PyConfig cfg;
    PyConfig_InitIsolatedConfig(&cfg);
    cfg.parse_argv = 0;
    check_status(PyConfig_SetBytesArgv(&cfg, argc, argv));
    cfg.write_bytecode = 0;
    cfg.site_import = 0;
    cfg.install_signal_handlers = 0;
    cfg.module_search_paths_set = 1;
    check_status(PyConfig_SetBytesString(&cfg, &cfg.program_name, argv[0]));
    check_status(PyConfig_SetBytesString(&cfg, &cfg.home, argv[1]));
    for (int i = 2; i <= 5; ++i) add_path(&cfg, argv[i]);
    check_status(Py_InitializeFromConfig(&cfg));
    PyConfig_Clear(&cfg);
    if (PyRun_SimpleString(
        "import sys\n"
        "sys.stderr = open(2, 'w', encoding='utf-8', closefd=False, buffering=1)\n"
        "sys.stdout = open(1, 'w', encoding='utf-8', closefd=False, buffering=1)\n"
        "assert sys.platform == 'ios', sys.platform\n"
        "allow_loopback = len(sys.argv) == 10 and sys.argv[9] == 'loopback'\n"
        "def no_network(event, args):\n"
        "    if allow_loopback and event == 'socket.__new__' and args[1:3] == (2, 1): return\n"
        "    if allow_loopback and event in ('socket.bind', 'socket.connect') and args[1][0] == '127.0.0.1': return\n"
        "    if event.startswith('socket.'): raise RuntimeError('unexpected socket')\n"
        "sys.addaudithook(no_network)\n"
        "import offline.mobile, sqlite3\n"
        "print(sys.platform, sys.version, sqlite3.sqlite_version, flush=True)\n"
    ) != 0) return 3;

    const int entry = argc == 10 && !strcmp(argv[9], "entry");
    if (argc == 10 && !entry) {
        if (strcmp(argv[9], "region") && strcmp(argv[9], "community") && strcmp(argv[9], "loopback")) return 8;
        FILE *script = fopen(argv[8], "rb");
        if (!script) return 9;
        int rc = PyRun_SimpleFileEx(script, argv[8], 1);
        if (Py_FinalizeEx() < 0) return 7;
        return rc ? 10 : 0;
    }
    int status = 4;
    FILE *out = fopen(argv[7], "wb");
    if (!out) return 5;
    LocalGuest *guest = LocalGuestOpen(argv[6], "Offline");
    const unsigned char *bytes = NULL;
    size_t length = 0;
    if (argc == 9 || entry) {
        FILE *input = fopen(argv[8], "rb");
        if (!input) goto done;
        unsigned char packet[514];
        unsigned index = 0;
        while (fread(packet, 1, 2, input) == 2) {
            size_t n = packet[0] * 256U + packet[1];
            if (!n || n > 512 || fread(packet + 2, 1, n, input) != n) break;
            if (index == (entry ? 8U : 38U)) {
                LocalGuestClose(guest);
                guest = LocalGuestOpen(argv[6], "Other");
            }
            if (!guest || LocalGuestExchange(guest, packet, n+2, &bytes, &length)
                || !length || fwrite(bytes, 1, length, out) != length) break;
            ++index;
        }
        if (index == (entry ? 13U : 39U) && feof(input) && !ferror(input)) status = 0;
        fclose(input);
        goto done;
    }
    if (!guest || LocalGuestSnapshot(guest, &bytes, &length) ||
        !emit(out, bytes, length, 37)) goto done;
    if (LocalGuestUpgrade(guest, 301, 12, &bytes, &length) ||
        !emit(out, bytes, length, 2)) goto done;
    LocalGuestClose(guest);
    guest = LocalGuestOpen(argv[6], "Other");
    if (!guest || LocalGuestSnapshot(guest, &bytes, &length) ||
        !emit(out, bytes, length, 37)) goto done;
    status = 0;
done:
    LocalGuestClose(guest);
    if (fclose(out)) status = 6;
    if (Py_FinalizeEx() < 0) status = 7;
    if (!status) puts(entry ? "PASS: 13 local city entry commands on iOS Simulator" :
                      argc == 9 ? "PASS: 39 local commands on iOS Simulator" :
                                  "PASS: GuestWorld on iOS Simulator, 76 frames");
    return status;
}
