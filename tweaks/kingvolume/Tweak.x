// KingVolume 1.1 – a liquid-glass volume HUD for SpringBoard (iOS 15–16)
// Style 0: a frosted glass on the left edge that fills like a glass of beer (waves, bubbles, foam,
//          16 Android-like steps). Style 1: the compact pill at the top from 1.0.
#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>

#define KV_DOMAIN CFSTR("com.king400.kingvolume")
#define KV_STEPS 16

@interface SBVolumeControl : NSObject
@end

static BOOL kvEnabled = YES, kvHaptics = YES;
static NSInteger kvTheme = 0, kvStyle = 0;

static void kvLoadPrefs(void);

#pragma mark - colours

// theme: 0 beer, 1 purple, 2 green, 3 blue, 4 rainbow
static NSArray *kvColors(void) {
	switch (kvTheme) {
		case 1: return @[(id)[UIColor colorWithRed:0.67 green:0.61 blue:1 alpha:1].CGColor, (id)[UIColor colorWithRed:0.47 green:0.36 blue:0.98 alpha:1].CGColor, (id)[UIColor colorWithRed:1 green:0.48 blue:0.36 alpha:1].CGColor];
		case 2: return @[(id)[UIColor colorWithRed:0.35 green:0.95 blue:0.55 alpha:1].CGColor, (id)[UIColor colorWithRed:0.07 green:0.55 blue:0.45 alpha:1].CGColor];
		case 3: return @[(id)[UIColor colorWithRed:0.45 green:0.85 blue:1 alpha:1].CGColor, (id)[UIColor colorWithRed:0.18 green:0.33 blue:0.95 alpha:1].CGColor];
		case 4: return @[(id)UIColor.systemPurpleColor.CGColor, (id)UIColor.systemBlueColor.CGColor, (id)UIColor.systemGreenColor.CGColor, (id)UIColor.systemYellowColor.CGColor, (id)UIColor.systemOrangeColor.CGColor, (id)UIColor.systemRedColor.CGColor];
		default: return @[(id)[UIColor colorWithRed:1.00 green:0.80 blue:0.30 alpha:1].CGColor, (id)[UIColor colorWithRed:0.96 green:0.62 blue:0.10 alpha:1].CGColor, (id)[UIColor colorWithRed:0.80 green:0.42 blue:0.04 alpha:1].CGColor];
	}
}

static UIImage *kvDot(CGFloat d, CGFloat alpha) {
	UIGraphicsImageRenderer *r = [[UIGraphicsImageRenderer alloc] initWithSize:CGSizeMake(d, d)];
	return [r imageWithActions:^(UIGraphicsImageRendererContext *c) {
		[[UIColor colorWithWhite:1 alpha:alpha] setFill];
		[[UIBezierPath bezierPathWithOvalInRect:CGRectMake(0, 0, d, d)] fill];
	}];
}

#pragma mark - liquid view

@interface KVLiquidView : UIView
@property (nonatomic) CGFloat level, target, phase, slosh;
@property (nonatomic, strong) CAGradientLayer *liquid;
@property (nonatomic, strong) CAShapeLayer *liquidMask, *bubbleMask, *foam, *shine;
@property (nonatomic, strong) CALayer *bubbleBox;
@property (nonatomic, strong) CAEmitterLayer *bubbles;
@property (nonatomic, strong) CADisplayLink *link;
@end

@implementation KVLiquidView
- (instancetype)initWithFrame:(CGRect)f {
	if ((self = [super initWithFrame:f])) {
		self.userInteractionEnabled = NO;
		_liquid = [CAGradientLayer layer];
		_liquid.frame = self.bounds;
		_liquid.startPoint = CGPointMake(0.5, 0); _liquid.endPoint = CGPointMake(0.5, 1);
		_liquidMask = [CAShapeLayer layer];
		_liquid.mask = _liquidMask;
		[self.layer addSublayer:_liquid];

		_bubbleBox = [CALayer layer];
		_bubbleBox.frame = self.bounds;
		_bubbleMask = [CAShapeLayer layer];
		_bubbleBox.mask = _bubbleMask;
		_bubbles = [CAEmitterLayer layer];
		_bubbles.frame = self.bounds;
		_bubbles.emitterShape = kCAEmitterLayerLine;
		_bubbles.emitterPosition = CGPointMake(f.size.width / 2, f.size.height + 4);
		_bubbles.emitterSize = CGSizeMake(f.size.width * 0.7, 1);
		CAEmitterCell *b = [CAEmitterCell emitterCell];
		b.contents = (id)kvDot(8, 0.85).CGImage;
		b.birthRate = 9; b.lifetime = 4.5;
		b.velocity = 34; b.velocityRange = 14;
		b.emissionLongitude = -M_PI_2; b.emissionRange = 0.25;
		b.xAcceleration = 0; b.yAcceleration = -6;
		b.scale = 0.42; b.scaleRange = 0.25; b.alphaRange = 0.35; b.alphaSpeed = -0.12;
		_bubbles.emitterCells = @[b];
		[_bubbleBox addSublayer:_bubbles];
		[self.layer addSublayer:_bubbleBox];

		_foam = [CAShapeLayer layer];
		_foam.fillColor = [UIColor colorWithWhite:1 alpha:0.93].CGColor;
		_foam.shadowColor = UIColor.whiteColor.CGColor; _foam.shadowOpacity = 0.35; _foam.shadowRadius = 3; _foam.shadowOffset = CGSizeZero;
		[self.layer addSublayer:_foam];

		_shine = [CAShapeLayer layer]; // a soft vertical highlight like light on glass
		_shine.fillColor = [UIColor colorWithWhite:1 alpha:0.16].CGColor;
		_shine.path = [UIBezierPath bezierPathWithRoundedRect:CGRectMake(f.size.width * 0.16, 10, 5, f.size.height - 20) cornerRadius:2.5].CGPath;
		[self.layer addSublayer:_shine];
	}
	return self;
}
- (void)applyTheme {
	self.liquid.colors = kvColors();
	self.foam.hidden = (kvTheme != 0); // foam only on beer
}
- (void)start {
	if (self.link) return;
	self.link = [CADisplayLink displayLinkWithTarget:self selector:@selector(tick)];
	[self.link addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
}
- (void)stop { [self.link invalidate]; self.link = nil; }
- (void)setTarget:(CGFloat)t { if (fabs(t - _target) > 0.001) self.slosh = MIN(1, self.slosh + 0.6); _target = t; }
- (UIBezierPath *)surfaceAt:(CGFloat)y amp:(CGFloat)amp closeTo:(CGFloat)bottom {
	CGFloat w = self.bounds.size.width;
	UIBezierPath *p = [UIBezierPath bezierPath];
	[p moveToPoint:CGPointMake(0, bottom)];
	for (CGFloat x = 0; x <= w + 0.5; x += 2) {
		CGFloat yy = y + sin(x / w * M_PI * 2.2 + self.phase) * amp + sin(x / w * M_PI * 4.1 - self.phase * 1.6) * amp * 0.35;
		[p addLineToPoint:CGPointMake(x, yy)];
	}
	[p addLineToPoint:CGPointMake(w, bottom)];
	[p closePath];
	return p;
}
- (void)tick {
	CGFloat h = self.bounds.size.height;
	self.level += (self.target - self.level) * 0.16;
	self.phase += 0.09 + self.slosh * 0.12;
	self.slosh *= 0.96;
	CGFloat lv = MAX(0, MIN(1, self.level));
	CGFloat amp = (lv < 0.005 || lv > 0.995) ? 0 : 2.4 + self.slosh * 4.5;
	CGFloat y = h * (1 - lv);
	[CATransaction begin]; [CATransaction setDisableActions:YES];
	UIBezierPath *body = [self surfaceAt:y amp:amp closeTo:h];
	self.liquidMask.path = body.CGPath;
	self.bubbleMask.path = body.CGPath;
	self.bubbles.birthRate = lv > 0.04 ? 1 : 0;
	if (!self.foam.hidden && lv > 0.02) {
		CGFloat fh = MIN(9, h * lv * 0.5);
		UIBezierPath *top = [self surfaceAt:y - fh amp:amp * 0.8 closeTo:y + 1.5];
		self.foam.path = top.CGPath;
		self.foam.opacity = 1;
	} else self.foam.opacity = 0;
	[CATransaction commit];
}
@end

#pragma mark - HUD

static UIWindow *kvWindow;
static UIView *kvGlass, *kvPill, *kvTrack, *kvFill;
static KVLiquidView *kvLiquid;
static NSMutableArray<UIView *> *kvTicks;
static CAGradientLayer *kvPillGradient;
static UIImageView *kvIcon;
static UILabel *kvLabel;
static NSTimer *kvHideTimer;
static int kvLastStep = -1;

static UIWindowScene *kvScene(void) {
	for (UIScene *s in [UIApplication sharedApplication].connectedScenes)
		if ([s isKindOfClass:[UIWindowScene class]]) return (UIWindowScene *)s;
	return nil;
}

static UIView *kvHost(void) {
	if (kvWindow) return kvWindow.rootViewController.view;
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
	return vc.view;
}

static void kvBuildGlass(void) {
	UIView *host = kvHost();
	CGFloat w = 62, h = 250;
	CGFloat x = 12, y = MAX(150, UIScreen.mainScreen.bounds.size.height * 0.2);
	kvGlass = [[UIView alloc] initWithFrame:CGRectMake(x, y, w, h)];
	kvGlass.alpha = 0;
	kvGlass.layer.shadowColor = UIColor.blackColor.CGColor; kvGlass.layer.shadowOpacity = 0.35; kvGlass.layer.shadowRadius = 18; kvGlass.layer.shadowOffset = CGSizeMake(0, 8);

	UIView *clip = [[UIView alloc] initWithFrame:kvGlass.bounds];
	clip.layer.cornerRadius = w / 2; clip.layer.cornerCurve = kCACornerCurveContinuous; clip.clipsToBounds = YES;
	UIVisualEffectView *blur = [[UIVisualEffectView alloc] initWithEffect:[UIBlurEffect effectWithStyle:UIBlurEffectStyleSystemUltraThinMaterialDark]];
	blur.frame = clip.bounds; [clip addSubview:blur];
	kvLiquid = [[KVLiquidView alloc] initWithFrame:clip.bounds];
	[kvLiquid applyTheme];
	[clip addSubview:kvLiquid];
	[kvGlass addSubview:clip];

	UIView *rim = [[UIView alloc] initWithFrame:kvGlass.bounds]; // glass edge
	rim.layer.cornerRadius = w / 2; rim.layer.cornerCurve = kCACornerCurveContinuous;
	rim.layer.borderWidth = 1.2; rim.layer.borderColor = [UIColor colorWithWhite:1 alpha:0.28].CGColor;
	rim.userInteractionEnabled = NO;
	[kvGlass addSubview:rim];

	kvTicks = [NSMutableArray array]; // Android-like steps along the right side
	CGFloat top = 34, bottom = h - 44, span = bottom - top;
	for (int i = 0; i < KV_STEPS; i++) {
		CGFloat ty = bottom - span * (i + 0.5) / KV_STEPS;
		UIView *t = [[UIView alloc] initWithFrame:CGRectMake(w - 15, ty - 1, 7, 2)];
		t.layer.cornerRadius = 1;
		t.backgroundColor = [UIColor colorWithWhite:1 alpha:0.22];
		[kvGlass addSubview:t];
		[kvTicks addObject:t];
	}

	kvLabel = [[UILabel alloc] initWithFrame:CGRectMake(0, 8, w, 20)];
	kvLabel.textAlignment = NSTextAlignmentCenter;
	kvLabel.textColor = UIColor.whiteColor;
	kvLabel.font = [UIFont monospacedDigitSystemFontOfSize:13 weight:UIFontWeightBold];
	kvLabel.layer.shadowColor = UIColor.blackColor.CGColor; kvLabel.layer.shadowOpacity = 0.5; kvLabel.layer.shadowRadius = 2; kvLabel.layer.shadowOffset = CGSizeZero;
	[kvGlass addSubview:kvLabel];

	kvIcon = [[UIImageView alloc] initWithFrame:CGRectMake((w - 24) / 2, h - 34, 24, 22)];
	kvIcon.contentMode = UIViewContentModeScaleAspectFit;
	kvIcon.tintColor = UIColor.whiteColor;
	kvIcon.layer.shadowColor = UIColor.blackColor.CGColor; kvIcon.layer.shadowOpacity = 0.45; kvIcon.layer.shadowRadius = 2; kvIcon.layer.shadowOffset = CGSizeZero;
	[kvGlass addSubview:kvIcon];

	[host addSubview:kvGlass];
}

static void kvBuildPill(void) {
	UIView *host = kvHost();
	CGRect screen = UIScreen.mainScreen.bounds;
	CGFloat w = MIN(260, screen.size.width - 40), h = 46, top = MAX(kvWindow.safeAreaInsets.top, 47) + 6;
	kvPill = [[UIView alloc] initWithFrame:CGRectMake((screen.size.width - w) / 2, top, w, h)];
	kvPill.layer.cornerRadius = h / 2; kvPill.layer.cornerCurve = kCACornerCurveContinuous; kvPill.clipsToBounds = YES; kvPill.alpha = 0;
	UIVisualEffectView *blur = [[UIVisualEffectView alloc] initWithEffect:[UIBlurEffect effectWithStyle:UIBlurEffectStyleSystemThickMaterialDark]];
	blur.frame = kvPill.bounds; [kvPill addSubview:blur];
	kvIcon = [[UIImageView alloc] initWithFrame:CGRectMake(14, (h - 20) / 2, 22, 20)];
	kvIcon.contentMode = UIViewContentModeScaleAspectFit; kvIcon.tintColor = UIColor.whiteColor; [kvPill addSubview:kvIcon];
	kvLabel = [[UILabel alloc] initWithFrame:CGRectMake(w - 54, 0, 42, h)];
	kvLabel.textColor = UIColor.whiteColor; kvLabel.textAlignment = NSTextAlignmentRight;
	kvLabel.font = [UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightSemibold]; [kvPill addSubview:kvLabel];
	kvTrack = [[UIView alloc] initWithFrame:CGRectMake(46, (h - 8) / 2, w - 108, 8)];
	kvTrack.backgroundColor = [UIColor colorWithWhite:1 alpha:0.16]; kvTrack.layer.cornerRadius = 4; kvTrack.clipsToBounds = YES; [kvPill addSubview:kvTrack];
	kvFill = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 0, 8)]; kvFill.layer.cornerRadius = 4; kvFill.clipsToBounds = YES;
	kvPillGradient = [CAGradientLayer layer]; kvPillGradient.colors = kvColors();
	kvPillGradient.startPoint = CGPointMake(0, 0.5); kvPillGradient.endPoint = CGPointMake(1, 0.5); kvPillGradient.frame = kvTrack.bounds;
	[kvFill.layer addSublayer:kvPillGradient]; [kvTrack addSubview:kvFill];
	[host addSubview:kvPill];
}

static UIView *kvCurrent(void) {
	if (kvStyle == 1) { if (!kvPill) kvBuildPill(); return kvPill; }
	if (!kvGlass) kvBuildGlass();
	return kvGlass;
}

static void kvHide(void) {
	UIView *v = kvCurrent();
	[UIView animateWithDuration:0.4 delay:0 options:UIViewAnimationOptionCurveEaseIn | UIViewAnimationOptionBeginFromCurrentState animations:^{
		v.alpha = 0;
		v.transform = kvStyle == 1 ? CGAffineTransformConcat(CGAffineTransformMakeScale(0.9, 0.9), CGAffineTransformMakeTranslation(0, -14))
		                           : CGAffineTransformConcat(CGAffineTransformMakeScale(0.92, 0.92), CGAffineTransformMakeTranslation(-24, 0));
	} completion:^(BOOL done) {
		if (done && v.alpha == 0) { kvWindow.hidden = YES; [kvLiquid stop]; }
	}];
}

static void kvShow(float volume) {
	volume = MAX(0, MIN(1, volume));
	UIView *v = kvCurrent();
	BOOL wasHidden = kvWindow.hidden || v.alpha < 0.05;
	kvWindow.hidden = NO;

	NSString *sym = volume <= 0.001 ? @"speaker.slash.fill" : volume < 0.34 ? @"speaker.wave.1.fill" : volume < 0.67 ? @"speaker.wave.2.fill" : @"speaker.wave.3.fill";
	kvIcon.image = [UIImage systemImageNamed:sym withConfiguration:[UIImageSymbolConfiguration configurationWithPointSize:15 weight:UIImageSymbolWeightSemibold]];
	kvLabel.text = [NSString stringWithFormat:@"%d%%", (int)lroundf(volume * 100)];

	if (wasHidden) {
		v.transform = kvStyle == 1 ? CGAffineTransformConcat(CGAffineTransformMakeScale(0.85, 0.85), CGAffineTransformMakeTranslation(0, -18))
		                           : CGAffineTransformConcat(CGAffineTransformMakeScale(0.9, 0.9), CGAffineTransformMakeTranslation(-30, 0));
		[UIView animateWithDuration:0.6 delay:0 usingSpringWithDamping:0.7 initialSpringVelocity:0.6 options:UIViewAnimationOptionBeginFromCurrentState animations:^{
			v.alpha = 1; v.transform = CGAffineTransformIdentity;
		} completion:nil];
	}

	int step = (int)lroundf(volume * KV_STEPS);
	if (kvStyle == 1) {
		[UIView animateWithDuration:0.28 delay:0 usingSpringWithDamping:0.85 initialSpringVelocity:0.4 options:UIViewAnimationOptionBeginFromCurrentState animations:^{
			CGRect f = kvFill.frame; f.size.width = kvTrack.bounds.size.width * volume; kvFill.frame = f;
		} completion:nil];
	} else {
		[kvLiquid start];
		kvLiquid.target = volume;
		for (int i = 0; i < (int)kvTicks.count; i++) {
			UIView *t = kvTicks[i];
			BOOL on = i < step;
			[UIView animateWithDuration:0.2 animations:^{
				t.backgroundColor = [UIColor colorWithWhite:1 alpha:on ? 0.95 : 0.22];
				t.transform = on ? CGAffineTransformMakeScale(1.25, 1) : CGAffineTransformIdentity;
			}];
		}
	}

	if (kvHaptics && step != kvLastStep) {
		UIImpactFeedbackGenerator *g = [[UIImpactFeedbackGenerator alloc] initWithStyle:(step == 0 || step == KV_STEPS) ? UIImpactFeedbackStyleMedium : UIImpactFeedbackStyleSoft];
		[g impactOccurredWithIntensity:(step == 0 || step == KV_STEPS) ? 1.0 : 0.45];
	}
	kvLastStep = step;

	[kvHideTimer invalidate];
	kvHideTimer = [NSTimer scheduledTimerWithTimeInterval:1.8 repeats:NO block:^(NSTimer *t) { kvHide(); }];
}

%hook SBVolumeControl
- (void)_presentVolumeHUDWithVolume:(float)volume {
	if (!kvEnabled) { %orig; return; }
	dispatch_async(dispatch_get_main_queue(), ^{ kvShow(volume); });
}
%end

static void kvLoadPrefs(void) {
	CFPreferencesAppSynchronize(KV_DOMAIN);
	id e = (__bridge_transfer id)CFPreferencesCopyAppValue(CFSTR("enabled"), KV_DOMAIN);
	id t = (__bridge_transfer id)CFPreferencesCopyAppValue(CFSTR("theme"), KV_DOMAIN);
	id s = (__bridge_transfer id)CFPreferencesCopyAppValue(CFSTR("style"), KV_DOMAIN);
	id h = (__bridge_transfer id)CFPreferencesCopyAppValue(CFSTR("haptics"), KV_DOMAIN);
	kvEnabled = e ? [e boolValue] : YES;
	kvTheme = t ? [t integerValue] : 0;
	kvStyle = s ? [s integerValue] : 0;
	kvHaptics = h ? [h boolValue] : YES;
	// rebuild with the new look next time it shows
	[kvLiquid stop];
	[kvGlass removeFromSuperview]; kvGlass = nil; kvLiquid = nil;
	[kvPill removeFromSuperview]; kvPill = nil;
}

static void kvPrefsChanged(CFNotificationCenterRef c, void *o, CFStringRef n, const void *obj, CFDictionaryRef u) {
	dispatch_async(dispatch_get_main_queue(), ^{ kvLoadPrefs(); });
}

%ctor {
	kvLoadPrefs();
	CFNotificationCenterAddObserver(CFNotificationCenterGetDarwinNotifyCenter(), NULL, kvPrefsChanged, CFSTR("com.king400.kingvolume/prefs"), NULL, CFNotificationSuspensionBehaviorDeliverImmediately);
	%init;
}
