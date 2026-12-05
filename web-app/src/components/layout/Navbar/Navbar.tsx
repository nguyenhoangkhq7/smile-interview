'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import Image from 'next/image';
import { usePathname, useRouter } from 'next/navigation';
import { BookOpen, BriefcaseBusiness, ChevronDown, History, LogOut, UserRound } from 'lucide-react';
import { AvatarImage } from '@/components/ui/avatar';
import { resolveAvatarUrl } from '@/services/profileService';
import { useAuthStore } from '@/store/authStore';
import styles from './navbar.module.css';
import ThemePicker from '../ThemePicker/ThemePicker';

const navLinks = [
  { 
    href: '/', 
    label: 'Trang chủ',
    icon: (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
        <path d="m12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z" />
      </svg>
    )
  },
  { 
    href: '/applications',
    label: 'Hồ sơ ứng tuyển',
    icon: (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="12" cy="12" r="10" />
        <circle cx="12" cy="12" r="6" />
        <circle cx="12" cy="12" r="2" />
      </svg>
    )
  },
  {
    href: '/practice',
    label: 'Ôn tập',
    icon: <BookOpen size={16} strokeWidth={2.5} aria-hidden="true" />,
  },
];

const accountLinks = [
  { href: '/profile', label: 'Hồ sơ cá nhân', icon: UserRound },
  { href: '/applications', label: 'Hồ sơ ứng tuyển', icon: BriefcaseBusiness },
  { href: '/history', label: 'Lịch sử phỏng vấn', icon: History },
];

export default function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const accountRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!dropdownOpen) return;
    const dismiss = (event: PointerEvent) => {
      if (event.target instanceof Node && !accountRef.current?.contains(event.target)) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, [dropdownOpen]);

  // ── Auth state from Zustand store ──────────────────────────────
  const { user, isAuthenticated, logout } = useAuthStore();
  const avatarSrc = resolveAvatarUrl(user?.avatarUrl);
  const isAdmin = isAuthenticated && user?.role === 'ADMIN';
  const isHr = isAuthenticated && user?.role === 'HR';
  const inHrWorkspace = isHr && (pathname === '/hr' || pathname.startsWith('/hr/'));

  const handleLogout = () => {
    logout();
    setDropdownOpen(false);
    router.push(isAdmin || inHrWorkspace ? '/login' : '/');
  };

  return (
    <header className={styles.header} data-site-navbar>
      <div className={styles.inner}>

        {/* Logo */}
        <Link href={isAdmin ? '/admin' : isHr ? '/hr' : '/'} className={styles.logo}>
          <Image src="/logo.png" alt="" width={64} height={64} className={styles.logoImg} unoptimized />
          <span className={styles.logoCopy}>
            <span className={styles.brandName}>Smile Interview</span>
            <span className={styles.brandTagline}>Career Mentorship</span>
          </span>
        </Link>

        {!isAdmin && !inHrWorkspace && (
          <nav className={styles.nav}>
            {navLinks.map((link) => {
              const isActive =
                pathname === link.href ||
                (link.href !== '/' && pathname.startsWith(`${link.href}/`));
              return (
                <Link
                  key={link.href}
                  href={link.href}
                  aria-current={pathname === link.href ? 'page' : undefined}
                  className={`${styles.navLink} ${isActive ? styles.navLinkActive : ''}`}
                >
                  {link.icon}
                  <span>{link.label}</span>
                </Link>
              );
            })}
          </nav>
        )}

        <div className={styles.actions}>
          {/* Auth / Profile section */}
          {isAuthenticated && user ? (
            <div className={styles.profileSection}>
              {/* Dropdown Menu Wrapper */}
              <div className="relative" ref={accountRef}
                onBlur={(event) => {
                  if (!event.currentTarget.contains(event.relatedTarget)) setDropdownOpen(false);
                }}
                onKeyDown={(event) => {
                  if (event.key === 'Escape' && dropdownOpen) {
                    setDropdownOpen(false);
                    triggerRef.current?.focus();
                  }
                }}>
                <button
                  type="button"
                  ref={triggerRef}
                  aria-expanded={dropdownOpen}
                  onClick={() => setDropdownOpen(open => !open)}
                  className={styles.dropdownTrigger}
                >
                  <AvatarImage
                    key={avatarSrc}
                    src={avatarSrc}
                    className={styles.accountAvatar}
                    fallback={<UserRound size={15} aria-hidden="true" />}
                  />
                  <span className={styles.username}>{user.username}</span>
                  <ChevronDown size={13} className={styles.dropdownIconChevron} aria-hidden="true" />
                </button>

                {/* Dropdown Menu list */}
                {dropdownOpen && (
                  <div className={styles.dropdownMenu}>
                    {/* User info details */}
                    <div className={styles.dropdownHeader}>
                      <p className={styles.dropdownName}>{user.username}</p>
                      <p className={styles.dropdownEmail}>{user.email}</p>
                    </div>

                    {/* User-only Menu Options */}
                    {!isAdmin && !isHr && (
                      <>
                        <div>
                          {accountLinks.map(({ href, label, icon: Icon }) => (
                            <Link key={href} href={href} className={styles.dropdownItem}
                              aria-current={pathname === href ? 'page' : undefined}
                              onClick={() => setDropdownOpen(false)}>
                              <span className={styles.itemIcon}><Icon size={15} aria-hidden="true" /></span>
                              {label}
                            </Link>
                          ))}
                        </div>

                        <div className={styles.dropdownDivider}></div>
                      </>
                    )}

                    {/* Log Out option */}
                    <div>
                      <button
                        type="button"
                        onClick={handleLogout}
                        className={styles.logoutButton}
                      >
                        <span className={styles.itemIcon}><LogOut size={15} aria-hidden="true" /></span>
                        Đăng xuất
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className={styles.authButtons}>
              <Link href="/login" className={styles.btnLogin}>Đăng nhập</Link>
              <Link href="/register" className={styles.btnRegister}>Bắt đầu miễn phí</Link>
            </div>
          )}
          <div className={styles.themeControl}><ThemePicker /></div>
        </div>
      </div>
    </header>
  );
}
