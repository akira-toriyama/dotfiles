{ username, ... }:

{
  # macOS defaults を宣言的に管理（system-inventory.md の表が入力）。
  # 放置時の電源（画面オフ/スリープ）は power.nix が所有。
  #
  # 持ち込まない判断:
  #   - spctl --master-disable (Gatekeeper 無効化) — セキュリティ低下を伴うため。
  #   - com.apple.screensaver askForPassword=0 (復帰時パスワード省略) — 2026-07-19 に
  #     自宅・自室の据え置き機を前提に「ロック解除する」へ方針転換したが、宣言化は
  #     不可能: ByHost 域のため system.defaults では書けず（CLAUDE.md の「既知の落とし穴」節）、
  #     現代 macOS のロック設定の正は sysadminctl。適用は手動 1 回
  #     `sysadminctl -screenLock off -password -`（この機体には適用済み。新 Mac でも手動）。
  # どうしても必要になったら個別に再考し、理由を本コメントに残すこと。

  system.defaults = {
    # === Finder ===
    finder = {
      AppleShowAllFiles = true;
      ShowStatusBar = true;
      ShowPathbar = true;
      AppleShowAllExtensions = true;             # NSGlobalDomain にも同キーを宣言（両ドメイン意図的に重複）
      ShowExternalHardDrivesOnDesktop = false;
      ShowHardDrivesOnDesktop = false;
      ShowMountedServersOnDesktop = false;
      ShowRemovableMediaOnDesktop = false;
    };

    # === Dock ===
    dock = {
      autohide = true;
      autohide-delay = 0.0;
      mru-spaces = false;                        # Space を使用順で並べ替えない
    };

    # === NSGlobalDomain（全アプリ横断）===
    NSGlobalDomain = {
      AppleShowAllExtensions = true;
      _HIHideMenuBar = true;
      "com.apple.swipescrolldirection" = false;  # ナチュラルスクロール OFF（従来方向）
      NSAutomaticWindowAnimationsEnabled = false; # 余計な window アニメ抑制（任意・健康的）
    };

    # === Window Manager / Stage Manager ===
    WindowManager = {
      EnableStandardClickToShowDesktop = false;  # デスクトップクリックで window 隠さない
    };

    # === 個別ドメイン（typed option に無いもの）===
    CustomUserPreferences = {
      "com.apple.finder" = {
        ShowTabView = true;
      };
      "com.apple.LaunchServices" = {
        LSQuarantine = false;                    # 未確認アプリ警告（download quarantine）無効
      };
      "com.apple.desktopservices" = {
        DSDontWriteNetworkStores = true;         # ネットワーク共有に .DS_Store を書かない
      };
      "NSGlobalDomain" = {
        NSAppSleepDisabled = true;               # App Nap 無効
      };
    };

    # === root's own domains (activation runs these as root, not as the user) ===
    CustomSystemPreferences = {
      # Exempts the subnet of the Tart VMs from Local Network privacy (Apple TN3179, macOS 15.5
      # or later). Without it, macOS drops packets of established ssh connections to a VM:
      # capsule's docs/design.md, `reason: NECP`. It takes effect after a restart of the Mac.
      # Kept to this subnet, because it lets every app reach the addresses without asking.
      "com.apple.network.local-network" = {
        AllowedEthernetLocalNetworkAddresses = [ "192.168.64.0/24" ];
        AllowedWiFiLocalNetworkAddresses = [ "192.168.64.0/24" ];
      };
    };
  };

  # ~/Library を Finder で見えるように（chflags nohidden）。
  # nix-darwin に直接の option がないので activationScript で冪等に処理。
  system.activationScripts.unhideLibrary.text = ''
    /usr/bin/chflags nohidden /Users/${username}/Library 2>/dev/null || true
  '';
}
