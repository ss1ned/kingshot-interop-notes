#ifndef LOCAL_GUEST_WORLD_H
#define LOCAL_GUEST_WORLD_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The host owns CPython. Use one thread per handle. All text is UTF-8.
   Open returns NULL on failure. Strings are copied during the call. */
typedef struct LocalGuest LocalGuest;
LocalGuest *LocalGuestOpen(const char *save_dir, const char *initial_name);

/* Returns 0 on success and -1 for a bridge error. A successful call may
   contain a game-level failure in the response (e.g. maximum level).
   Returned bytes are borrowed until the next operation or close.
   Use a fresh positive operation number per new upgrade. */
int LocalGuestSnapshot(LocalGuest *, const unsigned char **bytes, size_t *length);
int LocalGuestUpgrade(LocalGuest *, int building, int operation,
                      const unsigned char **bytes, size_t *length);
/* One local frame including its two-byte length. Output may contain several frames. */
int LocalGuestExchange(LocalGuest *, const unsigned char *packet, size_t size,
                       const unsigned char **bytes, size_t *length);
void LocalGuestClose(LocalGuest *);

#ifdef __cplusplus
}
#endif
#endif
