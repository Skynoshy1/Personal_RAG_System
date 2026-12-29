-- Bản tham chiếu schema Supabase pgvector cho docscope-pwa
-- LƯU Ý: Schema này ĐÃ ĐƯỢC CHẠY trên Supabase. Chỉ dùng để tham chiếu, không tự chạy lệnh xóa.

create extension if not exists vector;
create extension if not exists unaccent;

create table if not exists public.projects (
  id uuid primary key default gen_random_uuid(),
  code text unique not null,
  name text not null,
  drive_folder_id text,
  is_shared_standards boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists public.documents (
  id uuid primary key default gen_random_uuid(),
  project_id uuid references public.projects(id) on delete cascade,
  drive_file_id text unique not null,
  file_name text not null,
  mime_type text not null,
  drive_path text,
  content_sha256 text not null,
  status text not null default 'indexed', -- 'indexed' | 'unclassified' | 'error'
  modified_time timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.chunks (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references public.documents(id) on delete cascade,
  project_id uuid not null references public.projects(id) on delete cascade,
  chunk_index integer not null,
  content text not null,
  embedding vector(768) not null,
  fts tsvector,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists idx_chunks_project_id on public.chunks(project_id);
create index if not exists idx_chunks_embedding on public.chunks using hnsw (embedding vector_cosine_ops);
create index if not exists idx_chunks_fts on public.chunks using gin (fts);

create or replace function public.chunks_fts_trigger()
returns trigger
language plpgsql
as $$
begin
  new.fts := to_tsvector('simple', unaccent(coalesce(new.content, '')));
  return new;
end;
$$;

drop trigger if exists trg_chunks_fts on public.chunks;
create trigger trg_chunks_fts
before insert or update of content on public.chunks
for each row execute function public.chunks_fts_trigger();

alter table public.projects enable row level security;
alter table public.documents enable row level security;
alter table public.chunks enable row level security;

-- Hybrid RRF strict-scope search: luôn khóa cứng WHERE c.project_id = target_project_id
create or replace function public.match_chunks_strict(
  query_text text,
  query_embedding vector(768),
  target_project_id uuid,
  match_count integer default 8,
  min_similarity double precision default 0.55,
  rrf_k integer default 60
)
returns table (
  chunk_id uuid,
  document_id uuid,
  project_id uuid,
  file_name text,
  drive_path text,
  content text,
  similarity double precision,
  rrf_score double precision
)
language sql
stable
as $$
with vector_search as (
  select
    c.id,
    1 - (c.embedding <=> query_embedding) as similarity,
    row_number() over (order by c.embedding <=> query_embedding) as rank_ix
  from public.chunks c
  where c.project_id = target_project_id
    and (1 - (c.embedding <=> query_embedding)) >= min_similarity
  order by c.embedding <=> query_embedding
  limit match_count * 3
),
fts_search as (
  select
    c.id,
    row_number() over (
      order by ts_rank_cd(c.fts, plainto_tsquery('simple', unaccent(query_text))) desc
    ) as rank_ix
  from public.chunks c
  where c.project_id = target_project_id
    and query_text is not null
    and btrim(query_text) <> ''
    and c.fts @@ plainto_tsquery('simple', unaccent(query_text))
  limit match_count * 3
),
combined as (
  select
    coalesce(v.id, f.id) as id,
    coalesce(v.similarity, 0.0) as similarity,
    coalesce(1.0 / (rrf_k + v.rank_ix), 0.0) + coalesce(1.0 / (rrf_k + f.rank_ix), 0.0) as rrf_score
  from vector_search v
  full outer join fts_search f on f.id = v.id
)
select
  c.id as chunk_id,
  c.document_id,
  c.project_id,
  d.file_name,
  d.drive_path,
  c.content,
  cb.similarity,
  cb.rrf_score
from combined cb
join public.chunks c on c.id = cb.id
join public.documents d on d.id = c.document_id
where c.project_id = target_project_id
order by cb.rrf_score desc
limit match_count;
$$;

-- Seed 7 phạm vi dự án
insert into public.projects (code, name, is_shared_standards) values
  ('kha_van_can', 'Kha Van Can', false),
  ('ks_tam_vu', 'KS Tâm Vũ', false),
  ('gamuda_skybridge', 'Gamuda Skybridge', false),
  ('gamuda_hight_rise', 'Gamuda Hight Rise', false),
  ('btecons_admin', 'Quản trị & Nhân sự Btecons', false),
  ('bqt_mizuki', 'BQT Chung cư Mizuki', false),
  ('tcvn_shared', 'Tiêu chuẩn & Pháp luật VN', true)
on conflict (code) do nothing;
