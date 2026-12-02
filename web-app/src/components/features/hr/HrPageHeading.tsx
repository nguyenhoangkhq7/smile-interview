import Link, { type LinkProps } from 'next/link';
import { ArrowLeft } from 'lucide-react';
import styles from './hr-workspace.module.css';

export function HrPageHeading({ title, description, back }: {
  title: string;
  description?: string;
  back?: { href: LinkProps['href']; label: string };
}) {
  return <header className={styles.heading}>
    {back && <Link href={back.href} className={styles.back + ' ' + styles.link}>
      <ArrowLeft size={15} aria-hidden="true" />{back.label}
    </Link>}
    <h1>{title}</h1>
    {description && <p>{description}</p>}
  </header>;
}
