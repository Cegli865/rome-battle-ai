# Windows build of the Attila hook, cross-compiled on Linux with MinGW-w64. Attila is 32-bit.
# The game loads it as dinput8.dll (see README).
CC      = i686-w64-mingw32-gcc
CFLAGS  = -O2 -g -Wall -Wextra -Wno-unused-function -Wno-format-truncation -Wno-cast-function-type
LDFLAGS = -shared -static-libgcc -Wl,--enable-stdcall-fixup -Wl,--kill-at
LIBS    = -lws2_32

dinput8.dll: attila_hook_win.c
	$(CC) $(CFLAGS) $(LDFLAGS) -o $@.tmp attila_hook_win.c $(LIBS)
	mv -f $@.tmp $@

clean:
	rm -f dinput8.dll dinput8.dll.tmp
