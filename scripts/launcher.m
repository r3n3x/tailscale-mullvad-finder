#import <Cocoa/Cocoa.h>
#include <dlfcn.h>
#include <unistd.h>
int main(void) {
 @autoreleasepool {
    NSString *base = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"FinderSourcePath"];
    NSString *python = [base stringByAppendingPathComponent:@"venv/bin/python"];
    NSString *lib = [[[python stringByResolvingSymlinksInPath] stringByDeletingLastPathComponent] stringByDeletingLastPathComponent];
    NSString *dylib = [lib stringByAppendingPathComponent:@"lib/libpython3.13.dylib"];
    void *h = dlopen(dylib.fileSystemRepresentation, RTLD_NOW|RTLD_GLOBAL);
    int (*start)(int,char**) = h ? dlsym(h,"Py_BytesMain") : NULL;
    if (start && !chdir(base.fileSystemRepresentation) && !access("tailscale_mode.py",R_OK)) {
      setenv("PATH","/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",1);
      if (!access("venv/lib/tcl9.0/init.tcl", R_OK)) setenv("TCL_LIBRARY", [base stringByAppendingPathComponent:@"venv/lib/tcl9.0"].fileSystemRepresentation,1);
      if (!access("venv/lib/tk9.0/tk.tcl", R_OK)) setenv("TK_LIBRARY", [base stringByAppendingPathComponent:@"venv/lib/tk9.0"].fileSystemRepresentation,1);
      setenv("__PYVENV_LAUNCHER__", python.fileSystemRepresentation,1);
      char *args[] = {(char *)python.fileSystemRepresentation,"-B","tailscale_mode.py",NULL};
      if (start(3,args)==0) return 0;
    }
    [NSApplication sharedApplication];
    NSAlert *alert = [[NSAlert alloc] init];
    alert.messageText = @"Couldn’t open Tailscale Mullvad Finder";
    alert.informativeText = [NSString stringWithFormat:@"Check Documents access and the Python environment in %@.",base];
    [alert runModal];
    return 1;
 }
}
