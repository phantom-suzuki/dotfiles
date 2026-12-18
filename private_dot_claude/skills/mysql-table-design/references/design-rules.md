# MySQL テーブル設計の規則

`mysql-table-design` スキルの規則の本体。対象は MySQL 8.0 系の InnoDB（Aurora MySQL 3 を含む）。出典は末尾にまとめた。公式文書で確かめた日付は 2026-12-17 である。連携先の仕様は変わるので、判断に使う前に読み直す。

## 目次

1. 主キー
2. INT か BIGINT かの決め方
3. 外向けの識別子（`code`）とリレーションの命名
4. 組み合わせの一意性
5. 命名
6. データ型
7. NULL と DEFAULT
8. 外部キー
9. インデックス
10. 削除・監査・履歴
11. マルチテナント
12. 分析基盤との連携
13. 避ける形
14. 出典

## 1. 主キー

- 主キーは `id` 1 カラム。数値型で `NOT NULL AUTO_INCREMENT`
- 符号つき（signed）にする。`UNSIGNED` は使わない
  - Redshift の zero-ETL では `INT UNSIGNED` が `BIGINT` に、`BIGINT UNSIGNED` が `DECIMAL(20,0)` に変わる
  - Go の `int64` や Java の `long` は、`BIGINT UNSIGNED` の上半分を表せない
- 外部キーのカラムは、参照先の `id` と同じ型にする
- `id` の値に意味を持たせない。次の用途に使わない
  - 欠番の無い連番（伝票番号など）。AUTO_INCREMENT は、ロールバック、`INSERT IGNORE`、`INSERT ... ON DUPLICATE KEY UPDATE` で番号が飛ぶ
  - 作成順や作成時刻の証明。並行する `INSERT` では、番号の順とコミットの順が一致しない
- 主キーの無いテーブルを作らない。InnoDB は隠しの行 ID を作るが、CDC やオンラインのスキーマ変更で扱えない

### なぜ文字列やランダムな値を主キーにしないか

- InnoDB は主キーの順に行を格納する（クラスタインデックス）。ランダムな値は書き込みが B-tree 全体に散り、ページ分割とキャッシュミスが増える
- すべてのセカンダリインデックスが主キーの値を持つ。32 バイトの文字列を主キーにすると、インデックスごとに 1 行あたり 32 バイトが載る。`INT` は 4 バイト、`BIGINT` は 8 バイトで済む

## 2. INT か BIGINT かの決め方

BIGINT を既定にしない。テーブルごとに見積もって決め、根拠を残す。

1. 寿命のあいだに消費する番号の数を見積もる（行数ではなく、番号の消費）
   - 基本は「1 年あたりの `INSERT` の数 × 想定する年数（10 年を目安）」
   - マルチテナントにする予定があれば、想定するテナント数を掛ける
   - `ON DUPLICATE KEY UPDATE` や `INSERT IGNORE` を使うテーブルは、行が増えない実行も数える（実行回数 ≒ 消費する番号）
   - 削除して作り直す運用があれば、その回数も数える
2. signed `INT` の上限は 2,147,483,647（約 21 億）。見積もりが上限の 10 分の 1（約 2 億）以下なら `INT`、超えるなら `BIGINT`
3. 見積もりの数字と前提を、設計の根拠として書き残す

目安:

| テーブルの性質 | 例 | 多くの場合 |
|---|---|---|
| マスタ・設定 | 法人、権限、区分 | `INT` |
| 人や組織に比例する | 利用者、所属 | `INT` |
| 業務の取引に比例する | 注文、登録された文書 | 見積もりで決める |
| 操作のたびに増える | 閲覧の記録、操作ログ、イベント | `BIGINT` になりやすい |
| upsert で数える | 回数の集計、最終アクセス | 実行回数で見積もる。`BIGINT` になりやすい |

`INT` から `BIGINT` への変更は、テーブルの再構築と、参照するすべての外部キーの型変更を伴う。迷う幅に入ったら `BIGINT` を選ぶ。1 行あたりの差は 4 バイトと、セカンダリインデックス 1 本ごとの 4 バイトである。

## 3. 外向けの識別子（`code`）とリレーションの命名

連番の `id` を URL や API に出すと、件数や作成順を推測され、隣の番号を試される。外に出す資源には、推測できない識別子を別カラムで持つ。

- カラム名は、どのテーブルでも `code` にそろえる。`id` と呼ばない
- `NOT NULL` と `UNIQUE KEY` を付ける
- 値は暗号論的な乱数から作る（16 バイト以上）。作成時刻を隠したいときは、時刻を含む方式（UUIDv7、ULID）を使わない
- 16 進やアルファベットの固定長の値は、照合順序を `ascii_bin` などのバイナリ比較にする。既定の `utf8mb4_0900_ai_ci` は大文字と小文字を同じとみなす
- 外に出る資源にだけ付ける。全テーブルに機械的に付けない（インデックスが 1 本増える）
- 推測できない識別子は、認可の代わりにならない。取得のたびに、利用者とテナントの条件で認可する
- アプリの内部（結合、外部キー）は `id` を使い、境界（API の入出力、URL）でだけ `code` に変換する

### リレーションの命名

| 場所 | カラム名 | 参照先 |
|---|---|---|
| そのテーブル自身の外向けの識別子 | `code` | — |
| 他のテーブルへの通常のリレーション | `<テーブル名の単数形>_id` | 参照先の `id`（数値）。外部キー制約を張る |
| 履歴テーブルから他のテーブルを指すカラム | `<テーブル名の単数形>_code` | 参照先の `code`。外部キー制約は張らない |

- テーブル間のリレーションは `id` で張る。`code` で参照するのは、履歴テーブル（監査ログ、操作の記録など、追記だけのテーブル）に限る
- 履歴テーブルが `code` で参照するのは、参照先の行が消えても記録を読めるままにするためである。同じ理由で、このカラムには外部キー制約を張らない
- 同じテーブルを 2 つの役割で指すときは、役割を前に付ける（`actor_user_id`、`actor_user_code`）

## 4. 組み合わせの一意性

「記事 × 利用者」「利用者 × 日付」のように組み合わせで一意に決まるものは、`id` を主キーにしたうえで、複合の `UNIQUE KEY` で表す。

```sql
CREATE TABLE article_views (
  id          BIGINT NOT NULL AUTO_INCREMENT,
  article_id  BIGINT NOT NULL,
  user_id     INT    NOT NULL,
  viewed_at   DATETIME(6) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_article_views_article_user (article_id, user_id),
  KEY idx_article_views_user (user_id)
);
```

- `UNIQUE KEY` を必ず張る。張り忘れると、重複した行を DB が止めない
- カラムの順は、よく使う検索の先頭条件に合わせる。逆向きの検索があれば、もう一方を先頭にしたインデックスを足す
- `NULL` を含むカラムを `UNIQUE KEY` に入れない。MySQL は `NULL` 同士を重複とみなさない
- upsert で使うテーブルは、番号の消費を 2 章の手順で見積もる

## 5. 命名

MySQL に正解は無い。プロジェクトの既存の命名を優先し、無いときは次に合わせる。

- テーブル名・カラム名は小文字の snake_case。テーブル名は複数形
- 外部キーのカラムは `<参照先の単数形>_id`
- 日時は `<動詞の過去分詞>_at`（`created_at`、`deleted_at`）、日付は `<名詞>_on` か `<名詞>_date`
- 真偽値は肯定形（`is_active`。`is_not_deleted` は不可）
- インデックス名は `idx_<テーブル>_<カラム>`、一意は `uk_<テーブル>_<カラム>`、外部キーは `fk_<テーブル>_<参照先>`。名前を明示し、自動で付く名前に任せない
- 予約語、意味の薄い略語を使わない

## 6. データ型

| 対象 | 選ぶ型 | 注意 |
|---|---|---|
| 日時 | `DATETIME(6)`。接続とアプリを UTC にそろえる | `TIMESTAMP` は 2038 年までで、セッションのタイムゾーンで変換される |
| 金額 | `DECIMAL(p,s)`。通貨が複数なら通貨コードも持つ | `FLOAT` / `DOUBLE` は使わない |
| 真偽値 | `TINYINT(1)`（`BOOLEAN`） | 状態が 3 つ以上になりそうなら、最初から状態のカラムにする |
| 区分 | 値が固定で少なければ `ENUM` か、`VARCHAR` ＋ `CHECK`。値に属性が要る、頻繁に増えるなら参照テーブル | `ENUM` は値の追加が DDL になる。zero-ETL では `VARCHAR(1020)` になる |
| 文章 | `VARCHAR(n)`。上限は実データと入力の制限から決める | `TEXT` を習慣で選ばない。Redshift の `VARCHAR` は 65,535 バイトまで |
| 構造が決まらない属性 | `JSON` | 検索・結合・一意性に使う値は、JSON の中に置かずカラムにする |
| 固定長の記号（ハッシュ、コード） | `CHAR(n)` ＋ バイナリ比較の照合順序、または `BINARY(n)` | 既定の照合順序は大文字と小文字、アクセントを区別しない |
| バイナリ本体（画像など） | DB に入れず、オブジェクトストレージに置いてキーを持つ | `BLOB` は zero-ETL の対応表に無い |

文字コードは `utf8mb4`。照合順序はテーブルの既定を 1 つに決め、比較の意味が違うカラムだけ個別に指定する。

## 7. NULL と DEFAULT

- `NOT NULL` を基本にする。「未定」「該当なし」に意味があるカラムだけ `NULL` を許す
- 必須の値を、空文字や `0` の `DEFAULT` でごまかさない。入れ忘れを DB が止められなくなる
- `created_at` / `updated_at` は `DEFAULT CURRENT_TIMESTAMP(6)` と `ON UPDATE CURRENT_TIMESTAMP(6)` で DB に任せてよい

## 8. 外部キー

- 参照の整合は外部キー制約で保証する。子のカラムにはインデックスを張る
- `ON DELETE` / `ON UPDATE` は `RESTRICT`（または `NO ACTION`）にする。`CASCADE` / `SET NULL` / `SET DEFAULT` は使わない
  - Redshift の zero-ETL では、これらを持つテーブルが failed 状態になる
  - 連鎖する削除は、アプリのコードに明示的に書くほうが追いやすい
- 外部キーを張らない判断をするとき（gh-ost を使う、パーティションを切る、シャーディングする）は、孤児の行を見つける検査を用意し、理由を記録する
  - gh-ost は外部キーに対応しない
  - InnoDB のパーティションテーブルは外部キーと併用できない

## 9. インデックス

- 実際のクエリ（`WHERE`、`JOIN`、`ORDER BY`）から決める。カラムを見て張らない
- 複合インデックスは左端から効く。等値の条件を先、範囲と並べ替えを後に置く
- 既存の複合インデックスの先頭部分と同じインデックスを足さない
- セカンダリインデックスには主キーが含まれる。末尾に `id` を足さない
- 値の種類が少ないカラムの単独インデックスは効きにくい。複合インデックスの一部にする
- インデックスは書き込みを遅くし、容量を使う。使われていないものは消す（`sys.schema_unused_indexes`、`sys.schema_redundant_indexes`）

## 10. 削除・監査・履歴

- 論理削除（`deleted_at`）は、復元や保持が要るテーブルにだけ入れる。全テーブルに機械的に入れない
  - すべてのクエリに条件が要り、漏れると削除済みの行が見える
  - 一意の制約と相性が悪い。削除した値を再利用するなら、設計を別に決める
- `created_at` / `updated_at` は有用だが、監査の記録にはならない。誰が何を変えたかが要るなら、追記だけの履歴テーブルに残す
- 履歴・ログのテーブルは、追記だけにし、保持期間を最初に決める。期間で捨てるなら RANGE パーティションが候補になる
  - パーティションテーブルは、すべての一意キー（主キーを含む）にパーティションのカラムを含める必要がある。原則 P1 とぶつかるので、採るときは ADR に残す

## 11. マルチテナント

- 共有テーブル方式では、テナントに属するすべてのテーブルに `tenant_id`（または相当するカラム）を持つ
- 主キーは `id` のまま。テナント内の一意性は `UNIQUE KEY (tenant_id, <業務のキー>)` で表す
- テナントを起点に検索するインデックスは、`tenant_id` を先頭にする
- すべての読み書きに、テナントの条件を必ず付ける。アプリの共通処理で強制する
- AUTO_INCREMENT は、DB を分割（シャーディング）すると番号が衝突する。分割が現実の計画になったら、採番の方式を ADR で決め直す

## 12. 分析基盤との連携

Aurora MySQL から Redshift への zero-ETL 統合について、2026-12-17 に公式文書で確かめた内容。

| 項目 | 内容 |
|---|---|
| 主キー | 必須。無いテーブルは複製されない |
| 主キーの形 | 単一カラム・数値型に限る記載は無い。複合主キーや文字列の主キーも、対応する型なら連携できる |
| 外部キー | `CASCADE` / `SET NULL` / `SET DEFAULT` を持つテーブルは failed 状態になる |
| ストレージエンジン | InnoDB だけ |
| 型の対応 | `INT` → `INTEGER`、`INT UNSIGNED` → `BIGINT`、`BIGINT` → `BIGINT`、`BIGINT UNSIGNED` → `DECIMAL(20,0)`、`CHAR(n)` / `VARCHAR(n)` → `VARCHAR(n)`、`BINARY(n)` → `VARBYTE(n)`、`DATETIME` → `TIMESTAMP`、`JSON` → `SUPER`、`ENUM` → `VARCHAR(1020)` |
| 対応しない型 | 対応表に無い型を含むテーブルは同期が外れる。`BLOB` 系と空間型は表に無い |
| DDL | `ALTER TABLE` などで、そのテーブルが再同期になり、その間は照会できない |
| そのほか | XA トランザクションで統合が `Syncing` になる。binlog のフィルタを使わない |

連携するテーブルを設計するときの点検:

- 文字列の値に末尾の空白を入れない。Redshift は比較で末尾の空白を無視する
- Redshift の主キー・一意の制約は情報だけで、重複を止めない。ソートキーと分散キーは、分析のクエリから別に決める
- generated column とパーティションテーブルの扱いは、公式文書から読み取れなかった。使うなら検証環境で確かめる

DMS、Debezium、BigQuery の Datastream、Snowflake のコネクタも、主キー（または `NOT NULL` の一意キー）を前提にする。主キーの無いテーブルは、どの方式でも不利になる。

## 13. 避ける形

| 形 | 何が困るか | 代わり |
|---|---|---|
| 1 カラムにカンマ区切りで複数の値 | 外部キーもインデックスも効かない | 中間テーブル |
| EAV（`entity_id` / `attribute` / `value`） | 型・必須・制約が書けず、クエリが複雑になる | カラムにする。本当に動的なら `JSON` ＋ 検索用のカラム |
| 多態関連（`target_type` / `target_id`） | 外部キーを張れない | 対象ごとの関連テーブル、または共通の親テーブル |
| 何でも入る `JSON` / `BLOB` | 関係と検索条件が隠れる | 関係と検索条件はカラムにする |
| 主キーの無いテーブル | CDC・スキーマ変更・行の特定で困る | `id` を付ける |
| 意味のある値を主キーにする（メールアドレス、コード） | 値が変わると参照がすべて壊れる | `id` ＋ `UNIQUE KEY` |
| `id` という名前の文字列カラム | 原則 P3・P4 に反する | 数値の `id` ＋ `code` |
| 全テーブルに `deleted_at` | 条件の漏れ、一意の制約の破綻 | 要るテーブルにだけ入れる |

## 14. 出典

- MySQL 8.0 Reference Manual: Clustered and Secondary Indexes / Integer Types / InnoDB AUTO_INCREMENT Lock Modes / The DATE, DATETIME, and TIMESTAMP Types / FOREIGN KEY Constraints / Multiple-Column Indexes / Partitioning Keys, Primary Keys, and Unique Keys / Online DDL Operations — <https://dev.mysql.com/doc/refman/8.0/en/>
- Amazon Aurora User Guide: Requirements and limitations for zero-ETL integrations — <https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/zero-etl.reqs-lims.html>
- Amazon Aurora User Guide: Adding data to a source DB cluster and querying it（型の対応表） — <https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/zero-etl.querying.html>
- Amazon Redshift Database Developer Guide: Define primary key and foreign key constraints — <https://docs.aws.amazon.com/redshift/latest/dg/c_best-practices-defining-constraints.html>
- OWASP Cheat Sheet Series: Insecure Direct Object Reference Prevention — <https://cheatsheetseries.owasp.org/cheatsheets/Insecure_Direct_Object_Reference_Prevention_Cheat_Sheet.html>
- PlanetScale Blog: Why we chose NanoIDs for PlanetScale's API（内部の連番と外向けの識別子を分ける実例） — <https://planetscale.com/blog/why-we-chose-nanoids-for-planetscales-api>
- gh-ost: Requirements and limitations — <https://github.com/github/gh-ost/blob/master/doc/requirements-and-limitations.md>
- Percona Toolkit: pt-online-schema-change — <https://docs.percona.com/percona-toolkit/pt-online-schema-change.html>
- Skeema Documentation: Table features / lint — <https://www.skeema.io/docs/>
- Bill Karwin『SQL アンチパターン』（カンマ区切り、EAV、多態関連の分類）
