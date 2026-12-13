/* Virtual pointer: stays open and reads commands from /tmp/pointer.fifo.
 * m X Y = move, d = press, u = release  (screen 1280x720) */
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <linux/input-event-codes.h>
#include <wayland-client.h>
#include "vp.h"

static struct zwlr_virtual_pointer_manager_v1 *mgr;

static void global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t v)
{
	if (!strcmp(iface, zwlr_virtual_pointer_manager_v1_interface.name))
		mgr = wl_registry_bind(r, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
}
static void gone(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener listener = {global, gone};

int main(void)
{
	struct wl_display *dpy = wl_display_connect(NULL);
	if (!dpy)
		return 1;
	wl_registry_add_listener(wl_display_get_registry(dpy), &listener, NULL);
	wl_display_roundtrip(dpy);
	if (!mgr)
		return 2;
	struct zwlr_virtual_pointer_v1 *p = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(mgr, NULL);
	wl_display_roundtrip(dpy);
	mkfifo("/tmp/pointer.fifo", 0600);
	uint32_t t = 1000;
	for (;;) {
		FILE *f = fopen("/tmp/pointer.fifo", "r");
		char line[64];
		while (f && fgets(line, sizeof line, f)) {
			int x, y;
			t += 20;
			if (sscanf(line, "m %d %d", &x, &y) == 2)
				zwlr_virtual_pointer_v1_motion_absolute(p, t, x, y, 1280, 720);
			else if (line[0] == 'd' || line[0] == 'u')
				zwlr_virtual_pointer_v1_button(p, t, BTN_LEFT, line[0] == 'd');
			zwlr_virtual_pointer_v1_frame(p);
			wl_display_roundtrip(dpy);
		}
		if (f)
			fclose(f);
	}
}
