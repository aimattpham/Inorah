#import <AppKit/AppKit.h>
#import <WebKit/WebKit.h>

@interface InorahDelegate : NSObject <NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate>
@property (strong) NSWindow *window;
@property (strong) WKWebView *webView;
@property (strong) NSTask *server;
@property (strong) NSURL *root;
@property (strong) NSURL *logURL;
@property (strong) NSLock *logLock;
@property NSInteger port;
@property BOOL stopping;
@end

@implementation InorahDelegate

- (void)log:(NSString *)message {
    [self.logLock lock];
    @try {
        if (!self.logURL) return;
        NSString *line = [NSString stringWithFormat:@"[%@] %@\n",
            [[NSISO8601DateFormatter new] stringFromDate:[NSDate date]], message];
        NSData *data = [line dataUsingEncoding:NSUTF8StringEncoding];
        NSFileHandle *handle = [NSFileHandle fileHandleForWritingAtPath:self.logURL.path];
        if (handle) {
            [handle seekToEndOfFile];
            [handle writeData:data];
            [handle closeFile];
        } else {
            [data writeToURL:self.logURL atomically:YES];
        }
    } @finally { [self.logLock unlock]; }
}

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    self.logLock = [NSLock new];
    self.root = [[[NSBundle mainBundle].bundleURL URLByDeletingLastPathComponent] URLByResolvingSymlinksInPath];
    NSURL *logs = [self.root URLByAppendingPathComponent:@".inorah_logs" isDirectory:YES];
    [[NSFileManager defaultManager] createDirectoryAtURL:logs withIntermediateDirectories:YES attributes:nil error:nil];
    self.logURL = [logs URLByAppendingPathComponent:@"launcher.log"];
    [self log:@"Starting native Inorah window"];
    self.webView = [[WKWebView alloc] initWithFrame:NSZeroRect configuration:[WKWebViewConfiguration new]];
    self.webView.navigationDelegate = self;
    self.webView.UIDelegate = self;
    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 1440, 920)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"Inorah";
    self.window.minSize = NSMakeSize(760, 540);
    self.window.contentView = self.webView;
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    [self.webView loadHTMLString:@"<html><body style='font:18px -apple-system;display:grid;place-items:center;height:90vh;color:#475569'>Starting Inorah…</body></html>" baseURL:nil];
    [self start];
}

- (NSData *)fetch:(NSString *)address status:(NSInteger *)status {
    NSURL *url = [NSURL URLWithString:address];
    NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:url cachePolicy:NSURLRequestReloadIgnoringLocalCacheData timeoutInterval:2];
    [request setValue:@"no-cache" forHTTPHeaderField:@"Cache-Control"];
    dispatch_semaphore_t semaphore = dispatch_semaphore_create(0);
    __block NSData *result = nil;
    __block NSInteger code = 0;
    NSURLSessionDataTask *task = [[NSURLSession sharedSession] dataTaskWithRequest:request completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
        if ([response isKindOfClass:[NSHTTPURLResponse class]]) code = [(NSHTTPURLResponse *)response statusCode];
        result = data;
        dispatch_semaphore_signal(semaphore);
    }];
    [task resume];
    dispatch_semaphore_wait(semaphore, DISPATCH_TIME_FOREVER);
    if (status) *status = code;
    return result;
}

- (BOOL)ready:(NSInteger)port {
    NSString *base = [NSString stringWithFormat:@"http://127.0.0.1:%ld", (long)port];
    NSInteger status = 0;
    NSData *data = [self fetch:[base stringByAppendingString:@"/health"] status:&status];
    if (status != 200 || !data) return NO;
    id health = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
    if (![health isKindOfClass:[NSDictionary class]] || ![health[@"status"] isEqual:@"ok"] || !health[@"provider"]) return NO;
    data = [self fetch:[base stringByAppendingString:@"/"] status:&status];
    NSString *html = data ? [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding] : nil;
    return status == 200 && [html containsString:@"Inorah"] && [html containsString:@"id=\"root\""] && [html containsString:@"/assets/"];
}

- (void)start {
    NSURL *index = [self.root URLByAppendingPathComponent:@"frontend-vite/dist/index.html"];
    if (![[NSFileManager defaultManager] fileExistsAtPath:index.path]) {
        [self fail:@"The Inorah interface is missing. In frontend-vite, run npm run build, then reopen Inorah."];
        return;
    }
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        BOOL ready = [self ready:8001];
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.stopping) return;
            if (ready) [self loadPort:8001 reused:YES];
            else [self launchServer:8001];
        });
    });
}

- (void)launchServer:(NSInteger)port {
    if (self.stopping) return;
    NSURL *python = [self.root URLByAppendingPathComponent:@".venv/bin/python"];
    if (![[NSFileManager defaultManager] isExecutableFileAtPath:python.path]) {
        [self fail:@"The Inorah Python environment is missing. Run scripts/setup_mac.sh in the Inorah folder, then reopen Inorah."];
        return;
    }
    NSURL *serverLog = [self.root URLByAppendingPathComponent:@".inorah_logs/native-server.log"];
    if (![[NSFileManager defaultManager] fileExistsAtPath:serverLog.path])
        [[NSFileManager defaultManager] createFileAtPath:serverLog.path contents:nil attributes:nil];
    NSFileHandle *output = [NSFileHandle fileHandleForWritingAtPath:serverLog.path];
    if (!output) {
        [self fail:@"Inorah could not open its server log in .inorah_logs."];
        return;
    }
    [output seekToEndOfFile];
    NSTask *process = [NSTask new];
    process.executableURL = python;
    process.currentDirectoryURL = self.root;
    process.arguments = @[@"-m", @"uvicorn", @"app.main:app", @"--host", @"127.0.0.1", @"--port", [NSString stringWithFormat:@"%ld", (long)port]];
    NSMutableDictionary *env = [[[NSProcessInfo processInfo] environment] mutableCopy];
    env[@"PATH"] = [@"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:" stringByAppendingString:env[@"PATH"] ?: @""];
    if (!env[@"INORAH_STORE"]) env[@"INORAH_STORE"] = @"memory";
    if (!env[@"INORAH_EMBEDDER"]) env[@"INORAH_EMBEDDER"] = @"fake";
    if (!env[@"LLM_PROVIDER"]) env[@"LLM_PROVIDER"] = @"fake";
    process.environment = env;
    process.standardOutput = output;
    process.standardError = output;
    process.standardInput = [NSFileHandle fileHandleForReadingAtPath:@"/dev/null"];
    NSError *error = nil;
    if (![process launchAndReturnError:&error]) {
        [self log:[NSString stringWithFormat:@"Backend launch failed: %@", error.localizedDescription]];
        [self fail:@"Inorah could not start its Python backend. See .inorah_logs/native-server.log."];
        return;
    }
    self.server = process;
    [self log:[NSString stringWithFormat:@"Started backend on port %ld, pid %d", (long)port, process.processIdentifier]];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        for (NSInteger i = 0; i < 80; i++) {
            if ([self ready:port]) {
                dispatch_async(dispatch_get_main_queue(), ^{ [self loadPort:port reused:NO]; });
                return;
            }
            if (!process.isRunning) break;
            [NSThread sleepForTimeInterval:0.4];
        }
        dispatch_async(dispatch_get_main_queue(), ^{
            if (self.stopping) return;
            if (process.isRunning) [process terminate];
            self.server = nil;
            if (port == 8001) {
                [self log:@"Port 8001 did not serve the Inorah interface; trying 8002"];
                [self launchServer:8002];
            } else {
                [self fail:@"Inorah could not start its local interface. See .inorah_logs/native-server.log for details."];
            }
        });
    });
}

- (void)loadPort:(NSInteger)port reused:(BOOL)reused {
    if (self.stopping) return;
    self.port = port;
    [self log:[NSString stringWithFormat:@"Local interface ready on port %ld; reused backend: %@", (long)port, reused ? @"yes" : @"no"]];
    NSURL *url = [NSURL URLWithString:[NSString stringWithFormat:@"http://127.0.0.1:%ld/", (long)port]];
    [self.webView loadRequest:[NSURLRequest requestWithURL:url]];
}

- (void)fail:(NSString *)message {
    [self log:[@"Startup failed: " stringByAppendingString:message]];
    NSAlert *alert = [NSAlert new];
    alert.alertStyle = NSAlertStyleCritical;
    alert.messageText = @"Inorah could not start";
    alert.informativeText = message;
    [alert addButtonWithTitle:@"Quit"];
    [alert runModal];
    [NSApp terminate:nil];
}

- (void)webView:(WKWebView *)webView didFinishNavigation:(WKNavigation *)navigation {
    if (![webView.URL.host isEqual:@"127.0.0.1"]) return;
    [self log:@"Web view navigation finished"];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        [webView evaluateJavaScript:@"Boolean(document.getElementById('root') && document.getElementById('root').children.length)" completionHandler:^(id result, NSError *error) {
            [self log:[NSString stringWithFormat:@"Interface rendered: %@", [result isEqual:@YES] ? @"yes" : @"no"]];
        }];
    });
}

- (void)webView:(WKWebView *)webView didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    if (error.code == NSURLErrorCancelled) return;
    [self log:[@"Navigation failed: " stringByAppendingString:error.localizedDescription]];
    [self fail:@"The local Inorah interface could not be loaded. See .inorah_logs/launcher.log."];
}

- (void)webView:(WKWebView *)webView didFailNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    [self log:[@"Navigation failed: " stringByAppendingString:error.localizedDescription]];
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)action decisionHandler:(void (^)(WKNavigationActionPolicy))decisionHandler {
    NSURL *url = action.request.URL;
    BOOL allowed = [url.scheme isEqual:@"about"] || ([url.scheme isEqual:@"http"] && [url.host isEqual:@"127.0.0.1"] && url.port.integerValue == self.port && self.port != 0);
    decisionHandler(allowed ? WKNavigationActionPolicyAllow : WKNavigationActionPolicyCancel);
}

- (BOOL)applicationShouldHandleReopen:(NSApplication *)sender hasVisibleWindows:(BOOL)flag {
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    return YES;
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender { return YES; }

- (void)applicationWillTerminate:(NSNotification *)notification {
    self.stopping = YES;
    if (self.server.isRunning) {
        [self log:@"Stopping backend started by this window"];
        [self.server terminate];
    }
    [self log:@"Native window closed"];
}
@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSApplication *app = [NSApplication sharedApplication];
        __attribute__((objc_precise_lifetime)) InorahDelegate *delegate = [InorahDelegate new];
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];
        app.delegate = delegate;
        NSMenu *menu = [NSMenu new];
        NSMenuItem *item = [NSMenuItem new];
        NSMenu *appMenu = [NSMenu new];
        [appMenu addItemWithTitle:@"Quit Inorah" action:@selector(terminate:) keyEquivalent:@"q"];
        item.submenu = appMenu;
        [menu addItem:item];
        app.mainMenu = menu;
        [app run];
        (void)delegate;
    }
    return 0;
}
