#!/usr/bin/env python3
"""Reset USB (USBDEVFS_RESET) d'un périphérique par vendor:product. Aucune commande scanner."""
import fcntl, os, sys, glob
USBDEVFS_RESET = ord('U') << 8 | 20
vid, pid = (sys.argv[1] if len(sys.argv) > 1 else "0638:026a").split(":")
for d in glob.glob("/sys/bus/usb/devices/*"):
    try:
        if open(d+"/idVendor").read().strip()==vid and open(d+"/idProduct").read().strip()==pid:
            bus=int(open(d+"/busnum").read()); dev=int(open(d+"/devnum").read())
            fd=os.open(f"/dev/bus/usb/{bus:03d}/{dev:03d}", os.O_WRONLY)
            fcntl.ioctl(fd, USBDEVFS_RESET, 0); os.close(fd)
            print(f"reset ok: bus {bus} dev {dev}"); sys.exit(0)
    except FileNotFoundError: pass
print("device not found"); sys.exit(1)
