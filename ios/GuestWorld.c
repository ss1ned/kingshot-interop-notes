#define PY_SSIZE_T_CLEAN
#define Py_LIMITED_API 0x030B0000
#include <Python.h>
#include <stdlib.h>
#include "GuestWorld.h"

struct LocalGuest {
    PyObject *world;
    PyObject *buffer;
};

LocalGuest *LocalGuestOpen(const char *save_dir, const char *initial_name) {
    if (!save_dir || !*save_dir || !initial_name || !Py_IsInitialized()) return NULL;
    LocalGuest *guest = calloc(1, sizeof *guest);
    if (!guest) return NULL;
    PyGILState_STATE state = PyGILState_Ensure();
    PyObject *module = PyImport_ImportModule("offline.mobile");
    if (module) {
        guest->world = PyObject_CallMethod(module, "MobileWorld", "ss", save_dir, initial_name);
        Py_DECREF(module);
    }
    if (!guest->world) {
        PyErr_Clear();
        free(guest);
        guest = NULL;
    }
    PyGILState_Release(state);
    return guest;
}

static int issue(LocalGuest *guest, int building, int operation,
                 const unsigned char *packet, size_t size,
                 const unsigned char **bytes, size_t *length) {
    if (!bytes || !length) return -1;
    *bytes = NULL;
    *length = 0;
    if (!guest || !Py_IsInitialized()) return -1;
    PyGILState_STATE state = PyGILState_Ensure();
    PyObject *old = guest->buffer;
    if (packet)
        guest->buffer = PyObject_CallMethod(guest->world, "exchange", "y#",
                                            (const char *)packet, (Py_ssize_t)size);
    else if (operation == 0)
        guest->buffer = PyObject_CallMethod(guest->world, "snapshot", NULL);
    else
        guest->buffer = PyObject_CallMethod(guest->world, "upgrade", "ii", building, operation);
    Py_XDECREF(old);
    char *raw = NULL;
    Py_ssize_t count = 0;
    int status = -1;
    if (guest->buffer && PyBytes_AsStringAndSize(guest->buffer, &raw, &count) == 0) {
        *bytes = (const unsigned char *)raw;
        *length = (size_t)count;
        status = 0;
    } else {
        PyErr_Clear();
    }
    PyGILState_Release(state);
    return status;
}

int LocalGuestSnapshot(LocalGuest *guest, const unsigned char **bytes, size_t *length) {
    return issue(guest, 0, 0, NULL, 0, bytes, length);
}

int LocalGuestUpgrade(LocalGuest *guest, int building, int operation,
                      const unsigned char **bytes, size_t *length) {
    if (operation <= 0) {
        if (bytes) *bytes = NULL;
        if (length) *length = 0;
        return -1;
    }
    return issue(guest, building, operation, NULL, 0, bytes, length);
}

int LocalGuestExchange(LocalGuest *guest, const unsigned char *packet, size_t size,
                       const unsigned char **bytes, size_t *length) {
    if (!packet || size < 3 || size > 514) {
        if (bytes) *bytes = NULL;
        if (length) *length = 0;
        return -1;
    }
    return issue(guest, 0, 0, packet, size, bytes, length);
}

void LocalGuestClose(LocalGuest *guest) {
    if (!guest) return;
    PyGILState_STATE state = PyGILState_Ensure();
    PyObject *closed = PyObject_CallMethod(guest->world, "close", NULL);
    if (!closed) PyErr_Clear();
    Py_XDECREF(closed);
    Py_XDECREF(guest->buffer);
    Py_DECREF(guest->world);
    PyGILState_Release(state);
    free(guest);
}
