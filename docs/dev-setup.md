# 開発環境

ローカルで Elasticsearch を起動し、検索が返るところまでを確認する手順。

## 前提

- Docker と Docker Compose
- Docker に割り当てるメモリは 4GB 以上（ES のヒープを 1GB に固定している。ヒープ以外にもメモリを使う）
  - Colima の場合: `colima start --memory 4`
- 検索 UI を動かす場合は Node.js（版は `ui/.node-version`）と npm

## まとめて起動する

リポジトリ直下で実行する。

```bash
make dev
```

- Elasticsearch を起動して healthy になるまで待ち、検索 API（`localhost:8000`）と検索 UI（`localhost:3000`）を並行して起動する。個別の起動手順は下の「起動」「検索 API」「検索 UI」
- 前提: `books` に書誌を投入済み（下の「書誌の投入」）。投入は `make dev` に含まない
- `ui/node_modules` がなければ、先に `npm ci` を流す。依存を変えたとき（`ui/package-lock.json` が変わったとき）は流さないので、手で `cd ui && npm ci` を流す
- Ctrl+C で API と UI が止まる。Elasticsearch は動いたままで、次の `make dev` では起動を待たない。止めるときは「停止」の `docker compose down`
- API と UI の片方が終了すると（3000 番が埋まっているときの UI など）、もう片方も止めて `make dev` は失敗で終わる

## 起動

```bash
docker compose up -d
docker compose ps   # STATUS が (healthy) になるまで待つ（数十秒）
```

- `127.0.0.1:9200` でのみ待ち受ける。開発用に認証と TLS を切っているため、外部には公開しない
- データは名前付きボリューム `es-data` に保存される。`docker compose down` では消えず、`docker compose down -v` で消える

## 疎通確認

zsh では URL の `?` がグロブとして解釈されるので、URL はクォートで囲む。

### クラスタの状態

```bash
curl -s 'localhost:9200/_cluster/health?pretty'
```

`"status" : "green"` が返る。

### サンプルを1件 index する

```bash
curl -s -X POST 'localhost:9200/smoke-test/_doc?refresh=true' \
  -H 'Content-Type: application/json' \
  -d '{"title": "機械学習入門", "description": "初学者向けに機械学習の基礎を解説する"}'
```

`"result":"created"` が返る。index は自動で作られ、マッピングは動的に決まる。

この時点でクラスタの状態は `yellow` になる。単一ノードではレプリカを置く先が無いためで、異常ではない。

### 検索する

```bash
curl -s 'localhost:9200/smoke-test/_search?pretty' \
  -H 'Content-Type: application/json' \
  -d '{"query": {"match": {"title": "機械学習"}}}'
```

`hits.total.value` が `1` で、`_source` に index した文書が返る。

### 後片付け

```bash
curl -s -X DELETE 'localhost:9200/smoke-test'
```

## 書誌の投入

openBD の書誌を全件取得し、index `books` に投入する。内容紹介の有無では絞らない（[ADR-006](adr/006-all-records.md)）。取得（`fetch`）と投入（`load`）は別のコマンドで、index の設定を変えたときは `load` だけをやり直せばよい。

### 前提

- [uv](https://docs.astral.sh/uv/)（`brew install uv` または公式のインストーラ）。Python 3.13 は uv が `.python-version` を見て自動で入れる
- Elasticsearch が起動している（上の「起動」）

### 取得する

```bash
uv run fetch
```

- openBD に収録されている書誌を全件取り、`data/books.jsonl` に保存する。約195万件・約3.5GB になる（2026-11-30 の実測）。そのうち内容紹介（TextType 03、なければ 02）があるのは約13万件
- 所要時間は、Mac がスリープしなければ約50分（2026-11-27 の実測。当時も全件を取得してから絞っていたので、取得の量は同じ）。スリープすると、その間は止まる。`caffeinate -i uv run fetch` で流すとアイドルでのスリープを止められる（蓋を閉じたときのスリープは止まらない）
- 開発で手早く試すときは `uv run fetch --limit 1000` で打ち切る（数十秒）。書誌は `sha256(シード + ISBN)` の小さい順に取るので、シードが同じなら、openBD の収録件数が多少増減しても、ほぼ同じ書誌の集合になる
- レコードは openBD の JSON を加工せずに1行1件で保存する
- 途中で失敗しても前の `data/books.jsonl` は残る（一時ファイルの `data/books.jsonl.tmp` に書き、最後に置き換える）。置き換えの直前は、前のファイルと一時ファイルの両方の容量が要る
- openBD への1リクエストは 60 秒でタイムアウトする。通信エラー・タイムアウト・HTTP 429 / 5xx は、2・4・8・16 秒と間隔を伸ばしながら最大5回まで試す。それでも失敗すると終了コード 1 で終わる
- 全件の取得で、保存件数が前の `--out` の 90% 未満だと、置き換えずに終了コード 1 で終わる（openBD 側の障害などで少ししか取れなかったときに上書きしないため）。前のファイルが無いときと `--limit` を指定したときは比べない。本当に減った場合は、前のファイルを消すか `--out` を変えてやり直す
- `data/` は git の管理外。openBD のデータはリポジトリに含めない（[ADR-002](adr/002-data-source.md)）。評価に使う書誌の集合は取り直さない（[評価セット](evaluation.md) の「評価用のコーパス」）
- オプション: `--seed`（既定: 0）、`--limit`（既定: なし。全件）、`--out`（既定: `data/books.jsonl`）

### 投入する

```bash
uv run load
```

`books に N 件を投入した` が出る（N は `data/books.jsonl` の行数）。全件で約9分かかり、index は約550MB になる（2026-11-30 の実測）。

- 先に `data/books.jsonl` を全件読んで、投入する文書に変換できることを確かめてから、index を作り直す。入力の不備で既存の index を空にしないため。全件はメモリに載らないので、投入するときにもう一度読む
- 毎回 index `books` を削除して作り直してから投入する。index の定義は `src/book_search/ingest/books_index.json`
- `_id` は ISBN。再実行しても件数は増えない
- 接続先は環境変数 `ES_URL` で変えられる（既定: `http://localhost:9200`）
- オプション: `--input`（既定: `data/books.jsonl`）、`--index`（既定: `books`）

### 検索する

```bash
curl -s 'localhost:9200/books/_search?pretty' \
  -H 'Content-Type: application/json' \
  -d '{"query": {"match": {"description": "歴史"}}, "_source": ["isbn", "title"]}'
```

`hits.total.value` が 1 以上で、内容紹介に「歴史」を含む書誌が返る。`--limit 1000` で取った 1,000 件のうち、内容紹介があるのは1割に満たない（全件では約7%）ので、ヒットが少ないことがある。

## 検索 API

### 起動

```bash
uv run uvicorn book_search.api.app:app --reload
```

- `localhost:8000` で待ち受ける。`--reload` はコードの変更を検知して再起動する
- 前提: Elasticsearch が起動していて、`books` に書誌を投入済み（上の「書誌の投入」）
- 環境変数:
  - `ES_URL`: Elasticsearch の接続先（既定: `http://localhost:9200`）
  - `CORS_ORIGINS`: UI のオリジン。カンマ区切りで複数指定できる（既定: `http://localhost:3000`）

### 確認

```bash
curl -s 'localhost:8000/healthz'
```

`{"status":"ok"}` が返る。Elasticsearch に繋がらないとき、または `books` がないときは 503。

```bash
curl -s -G 'localhost:8000/search' --data-urlencode 'q=歴史' -d size=3 | python3 -m json.tool
```

`total`・`took_ms`・`hits`（各書誌と `score`）が返る。

URL に日本語をそのまま書くと（`'localhost:8000/search?q=歴史'`）、uvicorn は `Invalid HTTP request` として 400 を返す。`--data-urlencode` でエンコードして渡す。

- パラメータ: `q`（必須。空や空白だけは 422）、`size`（1〜100、既定 20）、`from`（0 以上、既定 0。`from + size` は 10000 以下）
- 範囲外の値は 422。Elasticsearch に繋がらないとき、または `books` がないときは 503

```bash
curl -s 'localhost:8000/books/<ISBN>' | python3 -m json.tool
```

`<ISBN>` には、検索結果の `isbn` の値（数字13桁）を入れる。書誌の7項目（`isbn`・`title`・`author`・`publisher`・`pubdate`・`cover`・`description`）が返る。`score` は含まない。

- `books` にない ISBN は 404。数字13桁でない（ハイフン付き・ISBN-10 など）は 422
- Elasticsearch に繋がらないとき、または `books` がないときは 503
- API の仕様は `localhost:8000/docs` でも見られる

### Python から検索する

検索ロジックは API に依存しない関数で、評価スクリプトなどから直接呼べる。

```python
from elasticsearch import Elasticsearch
from book_search.search import query

query.search(Elasticsearch("http://localhost:9200"), "歴史", size=3, from_=0)
```

## 検索 UI

### 起動

```bash
cd ui
npm ci
npm run dev
```

- `localhost:3000` で待ち受ける。3000 番が埋まっているときは、別のポートに移らずにエラーで止まる（検索 API の CORS の既定が `http://localhost:3000` のため）
- 前提: 検索 API が起動している（上の「検索 API」）
- 環境変数:
  - `VITE_API_URL`: 検索 API の接続先（既定: `http://localhost:8000`）。`VITE_API_URL=http://localhost:8001 npm run dev` のように渡す

### 確認

ブラウザで `localhost:3000` を開き、「探しているのは、」に続く空欄に `歴史` と入れて送ると、`/search?q=歴史` に移って検索結果が並ぶ。

### アイコンと OGP 画像の書き出し

アイコンや名前（`BRAND_NAME`）、OGP 画像の文言を変えたときは、`ui/` で次を流し、書き出したファイルをコミットする。

```bash
npm run brand:build
```

- 元のファイルは `ui/brand/` にある: アイコンの SVG（`icon.svg`）・OGP 画像の HTML の型（`og-image.html`）・書き出しのスクリプト（`build.ts`）
- `ui/public/` に `favicon.svg`・`favicon-32.png`・`apple-touch-icon.png`（180px）・`og-image.png`（1200×630）を書き出す
- PNG は手元の Chrome のヘッドレスモードで描画する。OGP 画像は Google Fonts を読むので、ネットワークに繋がっている必要がある
- 書き出したら、コミットの前に `ui/public/og-image.png` を開いて目で確かめる。フォントを読み込めないと、エラーにならずに別のフォント（Hiragino Sans など）で描かれる
- 環境変数:
  - `CHROME_PATH`: Chrome の実行ファイル（既定: `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`）
- `npm run build` には含まない。ビルドのたびに作り直さず、書き出したファイルをそのまま使う

### 整形・lint・テスト・ビルド

Prettier・ESLint・型チェック・Vitest・ビルドの実行方法と、テストの置き場所と方針は [実装ルール（UI）](coding-rules-ui.md) にある。

## 評価セットのプールを作る

評価セットのクエリごとに、判定する書籍の候補（プール）を集める。手順と決まりは [評価セット](evaluation.md) の「プールの作り方」にある。

### 前提

- 全件の書誌が `data/books.jsonl` にあり、index `books` に投入してある（上の「書誌の投入」）
- 型 D の言い換えを作るときだけ、Anthropic の API キーが要る（下の「API キーを置く」）

### API キーを置く

Anthropic の API を呼ぶコマンド（`paraphrase`・`judge`）は、API キーを使う。

- リポジトリの直下に `.env` を作り、`.env.example` と同じ形で `ANTHROPIC_API_KEY` にキーを書く。`.env` は git の管理外
- コマンドは、起動したときに `.env` を読む。すでに環境変数 `ANTHROPIC_API_KEY` があれば、そちらを使う
- Claude Code は、許可の設定（`.claude/project.settings.json` の `permissions.deny`）で、これらのコマンドを流せない。費用がかかるので、人が流す。Claude Code のセッションの中で流すときは、`! uv run paraphrase` のように先頭に `!` を付けて打つ（出力が会話に残る）
- Console で、ワークスペースに利用額の上限をかけておくとよい

### 型 D の言い換えを作る

```bash
uv run paraphrase
```

- 型 D のクエリごとに、Claude Opus 5.5 で言い換えを3つ作り、`eval/paraphrases.jsonl` に書き出す。送るのはクエリと意図の文だけ（[ADR-007](adr/007-llm-judging.md)）
- 言い換えは画面にも出る。意図から外れたものが無いかを人が読んで確かめてからコミットする

### 型 A・B の狙った本の候補を出す

```bash
uv run find-targets
```

- `data/books.jsonl` を書名・著者名で照合し、クエリごとに候補を新しい順に出す（最大20件）。約1分かかる
- どれを `target_isbn` にするかは人が決め、`eval/queries.jsonl` に書く

### プールを作る

```bash
uv run build-pool
```

- 検索と、書誌のファイルとの照合（狙った本の別の版）で候補を集め、`eval/pool.tsv` に書き出す。約3分かかる
- クエリごとの件数と、全体の組の数が出る
- 接続先は環境変数 `ES_URL` で変えられる（既定: `http://localhost:9200`）

## 評価セットを判定する

プールの組を LLM で判定して `eval/qrels.tsv` を作り、人の判定との一致を確かめる。決まりは [評価セット](evaluation.md) の「判定の方法」にある。

### 前提

- プール（`eval/pool.tsv`）があり、index `books` に評価用のコーパスを投入してある。判定に渡す書誌は ES から取る
- LLM の判定には API キーが要る（上の「API キーを置く」）

### LLM で判定する

```bash
uv run judge submit     # プールの全組を Batch API に送る（費用は約$10）
uv run judge collect    # 終わったら結果を集める
```

- `submit` は、`docs/evaluation.md` の「判定の基準」の節を指示文にして、1組1リクエストで送る。送ったバッチの ID は `data/judge-batch.json` に控える
- バッチは多くが1時間以内に終わる（最大24時間）。`collect` は、終わっていなければ進み具合を出して止まる
- 前のバッチを `collect` で集めるまで、次の `submit` は止まる（控えたバッチの ID を上書きしないため）。集めずに送り直すときは `--force` を付ける。同じバッチを2回集めることはできない
- `collect` は次を書き出す
  - `eval/qrels.tsv`: 判定
  - `eval/judge.json`: モデルの ID・指示文・実行日・バッチの ID・トークンの数
  - `data/judge-reasons.jsonl`: 判定の理由（書誌の文を引くことがあるので git の管理外）
- 判定できなかった組があれば一覧が出る。`uv run judge submit --missing` で、判定の無い組だけを送り直す（指示文が前回と同じときだけ）
- 指示文（「判定の基準」の節）を直したら、`--missing` を付けずに全組を判定し直す

### 人が判定する

```bash
uv run human-judge export    # 判定する組を選び、data/human-judgments.csv に書き出す
uv run human-judge import    # 点数を埋めた CSV を読み戻し、κ を出す
```

- `export` は、クエリごとに2〜3組（合計100組）を、決まったシードで選ぶ。何度流しても同じ組になる
- CSV を表計算ソフトで開き、`score` の列に 0〜3 を埋めて、CSV のまま保存する。LLM の点数は CSV に入らない
- 行は `no` の列で組に対応させる。並べ替えたり ISBN の表示が変わったりしても、`no` と `id` の列を消さなければよい
- `import` は、人の点数を `eval/human-qrels.tsv` に書き出し、LLM との線形の重み付き κ と、点数のずれた組を出す。LLM の判定（`eval/qrels.tsv`）が先に要る

## nDCG を測る

評価セットで、今の検索の nDCG@10 と judged@10 を測る。式と決まりは [評価セット](evaluation.md) の「指標」、測った値は [計測結果](results.md) にある。

### 前提

- index `books` に評価用のコーパスを投入してある（上の「書誌の投入」）。保存した run から計算し直すだけなら ES は要らない
- 判定（`eval/qrels.tsv`）がある

### 測る

```bash
uv run evaluate                                       # dev（27件）を測る
uv run evaluate --split test                          # test（13件）を測る。各段階の最後に1回だけ
uv run evaluate --save <構成の名前>                    # 検索結果を eval/runs/<構成の名前>.tsv にも保存する
uv run evaluate --config <構成の名前>                  # search.query.CONFIGS の構成で測る（既定: API と同じ構成）
uv run evaluate --run eval/runs/<構成の名前>.tsv       # 検索せずに、保存した run から計算し直す
```

- 全体の平均、型（A〜E）ごとの平均、クエリごとの値が出る
- `--save` は、`--split` によらず全クエリ（dev・test）の上位10件を保存する。構成を変えて測った結果を残すときに付ける
- 判定を足したあとは、比べる構成をすべて `--run` で計算し直してから比べる（同じ qrels で比べるため）
- 接続先は環境変数 `ES_URL` で変えられる（既定: `http://localhost:9200`）

### 構成を比べる

新しい構成を測り、未判定の本を判定に足してから、main の構成と比べる。手順の決まりと採否の基準は [評価セット](evaluation.md) の「新しい手法を測るとき」「構成の採用の基準」にある。

```bash
uv run evaluate --config <名前> --save <名前>          # 1. 構成を測り、run を保存する
uv run extend-pool eval/runs/<名前>.tsv               # 2. run の上位10件の未判定の組を eval/pool.tsv に足す
uv run judge submit --missing                         # 3. 足した組を判定する
uv run judge collect
uv run compare eval/runs/<main の構成>.tsv eval/runs/<名前>.tsv   # 4. 比べる（--split test で test）
```

- 構成は `src/book_search/search/query.py` の `CONFIGS` に、multi_match のパラメータ（`query` を除く）として足す
- `extend-pool` は、どこから入ったかの欄に run の名前（ファイル名から `.tsv` を除いたもの）を書く。名前は英数字と `_` `.` `-` だけにし、`build-pool` の集め方の名前（`current` など）と重ねない（重なると止まる）。同じ run を2回足しても組は増えない。判定済みの組は足さない
- `compare` は、2つの run を今の `eval/qrels.tsv` で計算し直して比べる。全体の Δ（候補 − 基準）・両者の judged@10・上がった・下がった・同じクエリの数・並べ替え検定の p 値・型ごとの差・クエリごとの差（Δ の小さい順）が出る。ES は要らない
- 採ると決めたら、`search.query.API_CONFIG` をその構成の名前に変える

### スコアの内訳を見る

```bash
uv run explain <クエリの id>      # 例: uv run explain q20
```

- dev のクエリ1件について、今の検索の上位10件と、判定で2点以上なのに上位10件に入らなかった本（「圏外」）を並べる
- 本ごとに、順位・判定の点数・スコア・書名、その下にフィールドごとの合計と語ごとの寄与が出る。`*` は本のスコアを決めたフィールド（`best_fields` なので最大のフィールドの合計がスコアになる）
- 圏外の本は、1行目の10位のスコアと比べて、どれだけ足りないかを見る
- `test` のクエリの id を渡すと、エラーで止まる（`test` の失敗に合わせた改善をしないため）
- index `books` と判定（`eval/qrels.tsv`）が要る。分析の結果は [計測結果](results.md) の「失敗の傾向」にある

## 整形・lint・テスト

ruff（整形・lint）と pytest の実行方法、テストの置き場所と方針は [実装ルール](coding-rules.md) にある。

Python と UI の検証は `./scripts/check` でまとめて流せる（ES が要るテストは含まない）。1つのファイルの整形と lint の自動修正は `./scripts/format <ファイル>`。

## 停止

```bash
docker compose down      # データは残る
docker compose down -v   # データも消す
```
