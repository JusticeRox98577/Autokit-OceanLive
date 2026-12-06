package com.justicemw.oceanandroidhome;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.ResolveInfo;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.*;
import java.util.*;

public class MainActivity extends Activity {
    private LinearLayout root;
    private android.content.pm.PackageManager pm;
    private int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }
    @Override public void onCreate(Bundle state) { super.onCreate(state); pm = getPackageManager(); render(); }
    @Override protected void onResume() { super.onResume(); if (pm != null) render(); }
    private TextView text(String s, int size) {
        TextView t = new TextView(this); t.setText(s); t.setTextSize(size);
        t.setTextColor(Color.WHITE); t.setPadding(dp(8), dp(8), dp(8), dp(8)); return t;
    }
    private void action(LinearLayout row, String label, View.OnClickListener click) {
        Button b = new Button(this); b.setText(label); b.setAllCaps(false); b.setMinHeight(dp(56));
        b.setOnClickListener(click); row.addView(b, new LinearLayout.LayoutParams(0,-2,1));
    }
    private void open(Intent intent) {
        try { startActivity(intent); }
        catch (RuntimeException e) { new AlertDialog.Builder(this).setTitle("Unable to open")
            .setMessage("This Android build does not expose that screen, or access is restricted.")
            .setPositiveButton("OK",null).show(); }
    }
    private Intent explicit(ResolveInfo app) {
        return new Intent(Intent.ACTION_MAIN).setComponent(new ComponentName(app.activityInfo.packageName, app.activityInfo.name))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
    }
    private List<ResolveInfo> list(String category) {
        List<ResolveInfo> result = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        for (ResolveInfo info : pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(category), 0)) {
            String key = info.activityInfo.packageName + "/" + info.activityInfo.name;
            if (info.activityInfo.enabled && info.activityInfo.exported && !getPackageName().equals(info.activityInfo.packageName) && seen.add(key)) result.add(info);
        }
        Collections.sort(result, new ResolveInfo.DisplayNameComparator(pm)); return result;
    }
    private void homes() {
        List<ResolveInfo> apps = list(Intent.CATEGORY_HOME);
        if (apps.isEmpty()) {
            new AlertDialog.Builder(this).setMessage("No other accessible home screen was found.").setPositiveButton("OK",null).show(); return;
        }
        String[] names = new String[apps.size()];
        for (int i=0;i<apps.size();i++) names[i]=apps.get(i).loadLabel(pm)+"\n"+apps.get(i).activityInfo.packageName;
        new AlertDialog.Builder(this).setTitle("Open another home screen").setItems(names,(d,i)->open(explicit(apps.get(i)))).setNegativeButton("Cancel",null).show();
    }
    private void render() {
        root = new LinearLayout(this); root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(16),dp(12),dp(16),dp(12)); root.setBackgroundColor(Color.rgb(16,25,37)); setContentView(root);
        root.addView(text("Ocean Android Home",28));
        root.addView(text("Installed apps and Android settings",16));
        LinearLayout row = new LinearLayout(this); root.addView(row);
        action(row,"Android settings", v->open(new Intent(Settings.ACTION_SETTINGS)));
        action(row,"Other home screens", v->homes());
        LinearLayout row2 = new LinearLayout(this); root.addView(row2);
        action(row2,"Home selection", v->open(new Intent(Settings.ACTION_HOME_SETTINGS)));
        action(row2,"Refresh apps", v->render());
        List<ResolveInfo> apps = list(Intent.CATEGORY_LAUNCHER);
        root.addView(text("Android "+Build.VERSION.RELEASE+"  |  "+apps.size()+" apps",14));
        ScrollView scroll = new ScrollView(this); root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        GridLayout grid = new GridLayout(this);
        int cols = getResources().getConfiguration().screenWidthDp >= 650 ? 4 : 2;
        grid.setColumnCount(cols); scroll.addView(grid);
        for (ResolveInfo app : apps) {
            LinearLayout tile = new LinearLayout(this); tile.setOrientation(LinearLayout.VERTICAL); tile.setGravity(Gravity.CENTER);
            tile.setPadding(dp(10),dp(14),dp(10),dp(14)); tile.setBackgroundResource(android.R.drawable.btn_default);
            ImageView icon = new ImageView(this); icon.setImageDrawable(app.loadIcon(pm)); tile.addView(icon,new LinearLayout.LayoutParams(dp(48),dp(48)));
            TextView label=text(app.loadLabel(pm).toString(),16); label.setTextColor(Color.BLACK); label.setGravity(Gravity.CENTER); label.setMaxLines(2);
            tile.addView(label,new LinearLayout.LayoutParams(-1,dp(56)));
            tile.setContentDescription(app.loadLabel(pm)); tile.setFocusable(true); tile.setClickable(true);
            tile.setOnClickListener(v->open(explicit(app)));
            GridLayout.LayoutParams p=new GridLayout.LayoutParams(); p.width=0; p.columnSpec=GridLayout.spec(GridLayout.UNDEFINED,1f);
            p.setMargins(dp(4),dp(4),dp(4),dp(4)); grid.addView(tile,p);
        }
        if(apps.isEmpty()) root.addView(text("No accessible apps found on this Android build.",16));
    }
}
