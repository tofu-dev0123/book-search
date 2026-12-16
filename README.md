# book-search

日本語書籍の検索 API と検索 UI。openBD の書誌データ（全件 約195万件）を Elasticsearch に投入し、索引語検索のベースラインから、索引語側の改善、ベクトル検索とのハイブリッド検索へ段階的に改善する。
各段階の検索品質を nDCG で測定し、段階ごとの改善幅を比較できるようにする。

## 技術構成

| 項目 | 採用 |
|---|---|
| データソース | openBD |
| 検索エンジン | Elasticsearch 9.5（Basic ライセンス） |
| 日本語の分割 | bigram |
| API・検索・投入・評価 | Python / FastAPI |
| UI | TypeScript |

## セットアップ

前提: Docker と Docker Compose（Docker に割り当てるメモリは 4GB 以上）

```bash
docker compose up -d
docker compose ps   # STATUS が (healthy) になるまで待つ
curl -s 'localhost:9200/_cluster/health?pretty'
```

Elasticsearch が `127.0.0.1:9200` で起動する。疎通確認と停止の手順は [docs/dev-setup.md](docs/dev-setup.md) を参照。

書誌を投入したあとは、`make dev` で Elasticsearch・検索 API（`localhost:8000`）・検索 UI（`localhost:3000`）をまとめて起動できる。Ctrl+C で止まるのは API と UI だけで、Elasticsearch は `docker compose down` で止める。前提（uv・Node.js）と書誌の投入は [docs/dev-setup.md](docs/dev-setup.md) を参照。

## 設計上の判断

判断の根拠と、選ばなかった選択肢を ADR に残している。

| ADR | 決定 |
|---|---|
| [001](docs/adr/001-language.md) | 実装言語に Python / FastAPI を採用する（UI は TypeScript） |
| [002](docs/adr/002-data-source.md) | 書籍データに openBD を使う |
| [003](docs/adr/003-search-engine.md) | 検索エンジンに Elasticsearch 9.5 を使う（RRF はアプリ側で計算する） |
| [004](docs/adr/004-japanese-tokenization.md) | 日本語の分割に bigram を使う |
| [005](docs/adr/005-stages.md) | 段階構成を見直し、生成検索を段階から外す |
| [006](docs/adr/006-all-records.md) | 内容紹介の有無で絞らず、openBD の全件を投入する |
| [007](docs/adr/007-llm-judging.md) | openBD の書誌を LLM に送り、評価セットの関連度を判定させる |
