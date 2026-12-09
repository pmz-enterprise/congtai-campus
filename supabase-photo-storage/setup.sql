-- ============================================================================
-- 重返一中 · 丛台老校区：免绑卡校园照片收集库（Supabase Storage + Postgres）
-- 使用方法：打开 Supabase 项目控制台 -> SQL Editor -> New query，粘贴本文件并点击 Run
-- ============================================================================

-- 1. 创建私有照片存储桶（单张上限 25 MB，仅允许图片格式）
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'campus-photos',
  'campus-photos',
  false,
  26214400,
  array[
    'image/jpeg',
    'image/jpg',
    'image/png',
    'image/webp',
    'image/heic',
    'image/heif',
    'image/avif',
    'image/gif',
    'image/bmp'
  ]
)
on conflict (id) do update
set file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

-- 2. 允许网页访客（免登录 anon）向 campus-photos/submissions/ 目录上传新照片
--    注意：仅开放 INSERT（只写），不开放 SELECT/DELETE，外部访客无法枚举或删除他人照片
drop policy if exists "Allow anon upload campus photos" on storage.objects;
create policy "Allow anon upload campus photos"
on storage.objects
for insert
to anon, authenticated
with check (
  bucket_id = 'campus-photos'
  and (storage.foldername(name))[1] = 'submissions'
);

-- 3. 创建投稿说明记录表（记录每批照片对应的建筑、年份、回忆说明与文件列表）
create table if not exists public.photo_submissions (
  id uuid primary key default gen_random_uuid(),
  submission_id text not null,
  created_at timestamptz not null default now(),
  area text not null,
  year text,
  description text,
  contributor text,
  page text,
  file_count integer not null default 1,
  files jsonb not null default '[]'::jsonb
);

alter table public.photo_submissions enable row level security;

grant usage on schema public to anon, authenticated;
grant insert on table public.photo_submissions to anon, authenticated;

drop policy if exists "Allow anon insert photo_submissions" on public.photo_submissions;
create policy "Allow anon insert photo_submissions"
on public.photo_submissions
for insert
to anon, authenticated
with check (true);
