// KingVolume – a pill-shaped volume HUD at the top of the screen (SpringBoard, iOS 15–16)
#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>

#define KV_DOMAIN CFSTR("com.king400.kingvolume")

@interface SBVolumeControl : NSObject
@end

static BOOL kvEnabled = YES, kvHaptics = YES;
static NSInteger kvTheme = 0; // 0 purple→coral, 1 WhatsApp green, 2 ocean blue, 3 rainbow, 4 white
static UIWindow *kvWindow;
static UIView *kvPill, *kvTrack, *kvFill;
static CAGradientLayer *kvGradient;
static UIImageView *kvIcon;
static UILabel *kvLabel;
static NSTimer *kvHideTimer;
static int kvLastStep = -1;

static void kvLoadPrefs(void) {
	CFPreferencesAppSynchronize(KV_DOMAIN);
	id e = (__bridge_transfer id)CFPreferencesCopyAppValue(CFSTR("enabled"), KV_DOMAIN);
	id t = (__bridge_transfer id)CFPreferencesCopyAppValue(CFSTR("theme"), KV_DOMAIN);
	id h = (__bridge_transfer id)CFPreferencesCopyAppValue(CFSTR("haptics"), KV_DOMAIN);
	kvEnabled = e ? [e boolValue] : YES;
	kvTheme = t ? [t integerValue] : 0;
	kvHaptics = h ? [h boolValue] : YES;
	kvWindow = nil; // rebuild with the new colours next time
}

static NSArray *kvColors(void) {
	switch (kvTheme) {
		case 1: return @[(id)[UIColor colorWithRed:0.15 green:0.83 blue:0.40 alpha:1].CGColor, (id)[UIColor colorWithRed:0.07 green:0.55 blue:0.49 alpha:1].CGColor];
		case 2: return @[(id)[UIColor colorWithRed:0.25 green:0.78 blue:1 alpha:1].CGColor, (id)[UIColor colorWithRed:0.20 green:0.35 blue:0.95 alpha:1].CGColor];
		case 3: return @[(id)UIColor.systemRedColor.CGColor, (id)UIColor.systemOrangeColor.CGColor, (id)UIColor.systemYellowColor.CGColor, (id)UIColor.systemGreenColor.CGColor, (id)UIColor.systemBlueColor.CGColor, (id)UIColor.systemPurpleColor.CGColor];
		case 4: return @[(id)UIColor.whiteColor.CGColor, (id)[UIColor colorWithWhite:0.85 alpha:1].CGColor];
		default: return @[(id)[UIColor colorWithRed:0.67 green:0.61 blue:1 alpha:1].CGColor, (id)[UIColor colorWithRed:0.56 green:0.48 blue:1 alpha:1].CGColor, (id)[UIColor colorWithRed:1 green:0.48 blue:0.36 alpha:1].CGColor];
	}
}

static UIWindowScene *kvScene(void) {
	for (UIScene *s in [UIApplication sharedApplication].connectedScenes)
		if ([s isKindOfClass:[UIWindowScene class]]) return (UIWindowScene *)s;
	return nil;
}

static void kvBuild(void) {
	if (kvWindow) return;
	UIWindowScene *scene = kvScene();
	CGRect screen = UIScreen.mainScreen.bounds;
	kvWindow = scene ? [[UIWindow alloc] initWithWindowScene:scene] : [[UIWindow alloc] initWithFrame:screen];
	kvWindow.frame = screen;
	kvWindow.windowLevel = UIWindowLevelStatusBar + 1000;
	kvWindow.userInteractionEnabled = NO;
	kvWindow.backgroundColor = UIColor.clearColor;
	UIViewController *vc = [UIViewController new];
	vc.view.backgroundColor = UIColor.clearColor;
	vc.view.userInteractionEnabled = NO;
	kvWindow.rootViewController = vc;

	CGFloat w = MIN(260, screen.size.width - 40), h = 46;
	CGFloat top = MAX(kvWindow.safeAreaInsets.top, 47) + 6;
	kvPill = [[UIView alloc] initWithFrame:CGRectMake((screen.size.width - w) / 2, top, w, h)];
	kvPill.layer.cornerRadius = h / 2;
	kvPill.layer.cornerCurve = kCACornerCurveContinuous;
	kvPill.clipsToBounds = YES;
	kvPill.alpha = 0;
	UIVisualEffectView *blur = [[UIVisualEffectView alloc] initWithEffect:[UIBlurEffect effectWithStyle:UIBlurEffectStyleSystemThickMaterialDark]];
	blur.frame = kvPill.bounds;
	[kvPill addSubview:blur];
	kvPill.layer.borderWidth = 0.5;
	kvPill.layer.borderColor = [UIColor colorWithWhite:1 alpha:0.12].CGColor;

	kvIcon = [[UIImageView alloc] initWithFrame:CGRectMake(14, (h - 20) / 2, 22, 20)];
	kvIcon.contentMode = UIViewContentModeScaleAspectFit;
	kvIcon.tintColor = UIColor.whiteColor;
	[kvPill addSubview:kvIcon];

	kvLabel = [[UILabel alloc] initWithFrame:CGRectMake(w - 54, 0, 42, h)];
	kvLabel.textColor = UIColor.whiteColor;
	kvLabel.textAlignment = NSTextAlignmentRight;
	kvLabel.font = [UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightSemibold];
	[kvPill addSubview:kvLabel];

	kvTrack = [[UIView alloc] initWithFrame:CGRectMake(46, (h - 8) / 2, w - 46 - 62, 8)];
	kvTrack.backgroundColor = [UIColor colorWithWhite:1 alpha:0.16];
	kvTrack.layer.cornerRadius = 4;
	kvTrack.clipsToBounds = YES;
	[kvPill addSubview:kvTrack];

	kvFill = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 0, 8)];
	kvFill.layer.cornerRadius = 4;
	kvFill.clipsToBounds = YES;
	kvGradient = [CAGradientLayer layer];
	kvGradient.colors = kvColors();
	kvGradient.startPoint = CGPointMake(0, 0.5);
	kvGradient.endPoint = CGPointMake(1, 0.5);
	kvGradient.frame = kvTrack.bounds; // full width; the fill view clips it
	[kvFill.layer addSublayer:kvGradient];
	[kvTrack addSubview:kvFill];

	kvPill.layer.shadowOpacity = 0;
	[vc.view addSubview:kvPill];
}

static void kvHide(void) {
	[UIView animateWithDuration:0.35 delay:0 options:UIViewAnimationOptionCurveEaseIn | UIViewAnimationOptionBeginFromCurrentState animations:^{
		kvPill.alpha = 0;
		kvPill.transform = CGAffineTransformConcat(CGAffineTransformMakeScale(0.9, 0.9), CGAffineTransformMakeTranslation(0, -14));
	} completion:^(BOOL done) { if (done && kvPill.alpha == 0) kvWindow.hidden = YES; }];
}

static void kvShow(float volume) {
	kvBuild();
	volume = MAX(0, MIN(1, volume));
	BOOL wasHidden = kvWindow.hidden || kvPill.alpha < 0.05;
	kvWindow.hidden = NO;

	NSString *sym = volume <= 0.001 ? @"speaker.slash.fill" : volume < 0.34 ? @"speaker.wave.1.fill" : volume < 0.67 ? @"speaker.wave.2.fill" : @"speaker.wave.3.fill";
	kvIcon.image = [UIImage systemImageNamed:sym withConfiguration:[UIImageSymbolConfiguration configurationWithPointSize:15 weight:UIImageSymbolWeightSemibold]];
	kvLabel.text = [NSString stringWithFormat:@"%d%%", (int)lroundf(volume * 100)];

	if (wasHidden) {
		kvPill.transform = CGAffineTransformConcat(CGAffineTransformMakeScale(0.85, 0.85), CGAffineTransformMakeTranslation(0, -18));
		[UIView animateWithDuration:0.55 delay:0 usingSpringWithDamping:0.72 initialSpringVelocity:0.6 options:UIViewAnimationOptionBeginFromCurrentState animations:^{
			kvPill.alpha = 1; kvPill.transform = CGAffineTransformIdentity;
		} completion:nil];
	}
	[UIView animateWithDuration:0.28 delay:0 usingSpringWithDamping:0.85 initialSpringVelocity:0.4 options:UIViewAnimationOptionBeginFromCurrentState animations:^{
		CGRect f = kvFill.frame; f.size.width = kvTrack.bounds.size.width * volume; kvFill.frame = f;
	} completion:nil];

	int step = (int)lroundf(volume * 16);
	if (kvHaptics && step != kvLastStep && (step == 0 || step == 16)) {
		UIImpactFeedbackGenerator *g = [[UIImpactFeedbackGenerator alloc] initWithStyle:UIImpactFeedbackStyleLight];
		[g impactOccurred];
	}
	kvLastStep = step;

	[kvHideTimer invalidate];
	kvHideTimer = [NSTimer scheduledTimerWithTimeInterval:1.6 repeats:NO block:^(NSTimer *t) { kvHide(); }];
}

%hook SBVolumeControl
// iOS 13–16: called whenever the system wants to show the volume HUD
- (void)_presentVolumeHUDWithVolume:(float)volume {
	if (!kvEnabled) { %orig; return; }
	dispatch_async(dispatch_get_main_queue(), ^{ kvShow(volume); });
}
%end

static void kvPrefsChanged(CFNotificationCenterRef c, void *o, CFStringRef n, const void *obj, CFDictionaryRef u) {
	dispatch_async(dispatch_get_main_queue(), ^{ kvLoadPrefs(); });
}

%ctor {
	kvLoadPrefs();
	CFNotificationCenterAddObserver(CFNotificationCenterGetDarwinNotifyCenter(), NULL, kvPrefsChanged, CFSTR("com.king400.kingvolume/prefs"), NULL, CFNotificationSuspensionBehaviorDeliverImmediately);
	%init;
}
