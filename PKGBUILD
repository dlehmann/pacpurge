# Local PKGBUILD: build from this repository with `makepkg -si`.
pkgname=pacpurge
pkgver=0.1.0
pkgrel=1
pkgdesc="Uninstall programs completely, including leftovers in your home folder"
url="https://github.com/dlehmann/pacpurge"
arch=('any')
license=('MIT')
depends=('python' 'pyside6' 'pacman' 'polkit')
optdepends=('flatpak: remove flatpak applications'
            'kservice: refresh the Plasma start menu right away')
source=()

package() {
  cd "$startdir"
  local site
  site=$(python -c "import sysconfig; print(sysconfig.get_path('purelib'))")

  install -Dm644 pacpurge/*.py -t "$pkgdir$site/pacpurge/"
  python -m compileall -q -d "$site/pacpurge" "$pkgdir$site/pacpurge"

  install -Dm755 /dev/stdin "$pkgdir/usr/bin/pacpurge" <<'EOF'
#!/usr/bin/python3
import sys
from pacpurge.__main__ import main
sys.exit(main())
EOF

  install -Dm644 data/pacpurge.desktop -t "$pkgdir/usr/share/applications/"
  local icons="$pkgdir/usr/share/icons/hicolor"
  install -Dm644 data/pacpurge.svg -t "$icons/scalable/apps/"
  # Simplified artwork stays legible at small sizes.
  for size in 16 22 24 32; do
    install -Dm644 data/pacpurge-small.svg "$icons/${size}x${size}/apps/pacpurge.svg"
  done
  install -Dm644 data/pacpurge-symbolic.svg -t "$icons/symbolic/apps/"
  install -Dm644 data/pacpurge-sync.path data/pacpurge-sync.service \
    -t "$pkgdir/usr/lib/systemd/user/"
  install -Dm644 LICENSE -t "$pkgdir/usr/share/licenses/$pkgname/"
  install -Dm644 README.md -t "$pkgdir/usr/share/doc/$pkgname/"
}
