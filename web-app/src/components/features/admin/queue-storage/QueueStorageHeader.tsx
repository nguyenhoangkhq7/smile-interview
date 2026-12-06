'use client';

import React from 'react';

export default function QueueStorageHeader() {
  return (
    <div className="space-y-1">
      <h1 className="text-2xl font-semibold leading-8 tracking-tight text-text-primary">
        Hàng đợi & Lưu trữ
      </h1>
      <p className="max-w-2xl text-sm leading-5 text-text-secondary">
        Giám sát tiến trình phân tích nền không đồng bộ và quản lý dung lượng lưu trữ hệ thống.
      </p>
    </div>
  );
}
