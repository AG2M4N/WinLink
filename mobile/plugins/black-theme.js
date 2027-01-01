// What Android draws by itself, in WinLink's colours (App.tsx): the moment before the app draws (a white
// flash otherwise), and the buttons of its dialogs and the text cursor (teal otherwise).
const { AndroidConfig, withAndroidColors, withAndroidStyles } = require("expo/config-plugins");
const { assignStylesValue, getAppThemeGroup } = AndroidConfig.Styles;

const COLORS = { splashscreen_background: "#0E0E0E", accent: "#F7EB67" };
const LAUNCH = { name: "Theme.App.SplashScreen", parent: "AppTheme" };

module.exports = function withBlackTheme(config) {
  config = withAndroidColors(config, (c) => {
    for (const [name, value] of Object.entries(COLORS)) {
      c.modResults = AndroidConfig.Colors.assignColorValue(c.modResults, { name, value });
    }
    return c;
  });
  return withAndroidStyles(config, (c) => {
    const set = (parent, name, value, targetApi) => {
      c.modResults = assignStylesValue(c.modResults, { add: true, parent, name, value, targetApi });
    };
    set(LAUNCH, "android:windowBackground", "@color/splashscreen_background");                      // Android 8 to 11
    set(LAUNCH, "android:windowSplashScreenBackground", "@color/splashscreen_background", "31");    // 12 and newer: with the icon
    set(getAppThemeGroup(), "colorAccent", "@color/accent");
    return c;
  });
};
