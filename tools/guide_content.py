"""図解セル（Notebook）と図解ガイド（HTML）の文章の正本

build_notebooks.py が各節の SQL の前に Markdown セルとして差し込み、build_guides.py が Part ごとの HTML にする。
文章の中の `...` はコード、**...** は強調として扱う（Notebook ではそのまま Markdown、HTML では code・strong になる）。
数値は 2026-11-24〜12-03 の検証結果と公式ドキュメントにあるものだけを書く。
"""

GUIDE_DATE = "20261125"

GUIDES: dict[int, dict] = {
    1: {
        "notebook": "01_part1_route.ipynb",
        "file": f"{GUIDE_DATE}-part1-route-guide.html",
        "title": "Part 1 問い合わせを仕分ける",
        "lede": "チャット窓口に届いた問い合わせ14件を、Snowflake Decision で「区分」「緊急度」「個人情報の有無」に判定し、"
                "SQL の閾値で振り分け先を決めます。各セルで AI が何を返し、SQL がそれをどう使うかを図で示します。",
        "summary": [
            "Snowflake Decision は答えのラベルだけでなく、選択肢ごとの確率と confidence を返す",
            "AI が出すのは確率まで。振り分け先を決めるのは、業務で決めた閾値を書いた SQL",
            "1-3 で判定結果を表に保存し、1-4 はその表を読む（AI 関数を何度も呼ばない）",
        ],
        "sections": {
            "1-2": {
                "heading": "1-2 区分を判定する（choice）",
                "fig": "p1-choice",
                "caption": "1-2 の入力と出力。棒の長さはイメージで、実際の値は SQL の結果で確かめる",
                "body": [
                    "1つの問い合わせ文（state）と区分の定義（criteria）を JSON にして AI_COMPLETE に渡します。"
                    "Snowflake Decision は5つの区分それぞれに確率を付けて返し、確率がいちばん大きい区分を choice とします。",
                    "confidence は「選んだ区分の確率」ではありません。5つの確率がどれだけ1つに偏っているかを表す値で、"
                    "公式ドキュメントでは 1 − H ／ ln n（H は確率のエントロピー、n は選択肢の数）と定義されています。"
                    "全区分が同じ確率なら 0、1つに集中するほど 1 に近づきます。",
                ],
                "points": [
                    "`inquiry_type` と `probability`：選ばれた区分と、その区分の確率",
                    "`confidence`：ID 1 のように1つの区分に集中した問い合わせは高く、ID 2・ID 4 のように general と individual で割れた問い合わせは低い",
                    "`probabilities`：5区分すべての確率。合計は 1",
                    "次の演習セルは選択肢を3つに減らす。当てはまる区分がないとき、ID 1・ID 10 の確率がどこへ流れるかを見る",
                ],
            },
            "1-3": {
                "heading": "1-3 区分・緊急度・個人情報を1回で判定し、保存する",
                "fig": "p1-types",
                "caption": "1回の呼び出しに並べる3つの質問の型と、それぞれが返す値。数直線の点は例",
                "body": [
                    "1回の AI_COMPLETE の questions に、型の違う3つの質問を並べます。"
                    "choice は選択肢から1つを選び、score は低い順に並べた段階の基準で評価し、noul は文が正しい確率を返します。",
                    "score は「確率で重み付けした段階の位置」です。3段階なら 0〜2 の小数になり、整数とは限りません。"
                    "noul は真偽値ではなく確率なので、どこから「含む」と扱うかは使う側が閾値で決めます。",
                    "結果は r 列（VARIANT）のまま `CORE.INQUIRY_DECISIONS` に保存します。1-4 はこの表を読むので、AI 関数を呼び直しません。",
                ],
                "points": [
                    "`r:answers` の下に `inquiry_type`・`urgency`・`has_personal_info` の3つのキーがある",
                    "`urgency` の `score` が 0〜2 の小数になっている",
                    "`has_personal_info` の `noul` を、氏名・電話番号・証券番号が書かれた問い合わせ（ID 8 など）と、書かれていない問い合わせで比べる",
                ],
            },
            "1-4": {
                "heading": "1-4 閾値で振り分ける",
                "fig": "p1-route",
                "caption": "1-4 の CASE 式の判定順と、検証時の振り分け結果",
                "body": [
                    "1-3 で保存した値に、CASE 式で閾値を当てます。CASE 式は上の条件から順に調べ、最初に当てはまった行で振り分け先が決まります。"
                    "条件の並び順もルールの一部です。",
                    "先頭の行は「判定できなかった」場合です。AI 関数が処理できないと値が NULL になり、そのままでは最後の ELSE（エージェントが回答）に落ちます。"
                    "迷ったら人に回す側に倒すため、先頭で clarify にします。",
                    "エージェントが答えるかどうかは、選んだ区分の confidence ではなく、general と individual の確率の合計（agent_probability）で決めます。"
                    "ID 2・ID 4 は general と individual の間で迷うので confidence は低くなりますが、どちらもエージェントが答える区分なので合計は高くなります。"
                    "確率が選択肢ごとに返るので、このようなルールを SQL で書けます。",
                ],
                "points": [
                    "`route`：検証時は ID 9 が human_urgent、ID 1 が other_desk、ID 6 が procedure_desk、ID 10 が clarify、それ以外が agent",
                    "ID 2・ID 4 は `type_confidence` が低くても `agent_probability` が 0.6 以上で、agent に振り分けられる",
                    "1.5 と 0.6 は業務で決める値。まとめの演習で、変えると有人対応に回る件数がどう変わるかを話し合う",
                ],
            },
        },
        "closing": "ここで決めた criteria と閾値は、Part 5 の振り分けプロシージャ `route_inquiry` にそのまま入れます。"
                   "エージェントが最初に行う振り分けは、LLM の判断ではなく、この確率と閾値で決まります。",
    },
    2: {
        "notebook": "02_part2_documents.ipynb",
        "file": f"{GUIDE_DATE}-part2-documents-guide.html",
        "title": "Part 2 届いた書類を読む",
        "lede": "安心さんから届いた2つの書類（海外旅行保険金請求書と、1日自動車保険の事故写真）を AI で読み、"
                "契約データと突き合わせて「要確認」の項目を見つけます。",
        "summary": [
            "AI が書類から値を取り出し、決まった比較は SQL で行い、要確認の項目を人が確かめる",
            "AI_EXTRACT のスコア（scores）は、人が確認すべき項目の目印になる",
            "確認結果は1つの表 `CORE.CLAIM_DOC_CHECKS` にまとめ、Part 5 のエージェントが代理店からの照会に返す",
        ],
        "sections": {
            "overview": {
                "heading": "Part 2 の全体像",
                "fig": "p2-overview",
                "caption": "Part 2 で作る表と処理の流れ。太枠は AI 関数や SQL の処理、二重線はテーブル",
                "body": [
                    "請求書（2-A）と事故写真（2-B）は、別々の流れで確認結果の表を作り、最後に 2-C で1つの表にまとめます。"
                    "2-B は時間が押したら省略でき、その場合は用意してある見本の表を使います。",
                    "各セルを実行したら、図のどの表ができたかを確かめながら進めてください。",
                ],
                "points": [],
            },
            "2-1": {
                "heading": "2-1 事故と書類のつながり",
                "fig": "p2-files",
                "caption": "書類のメタデータを持つテーブルと、ファイルを置くステージの関係",
                "body": [
                    "書類のファイルそのものはステージ `@tm_handson.shared.docs` に置き、テーブル `CORE.CLAIM_DOCUMENTS` には"
                    "「どの事故の、何の書類か」とファイルの場所（relative_path）だけを持たせます。非構造化データのメタデータの持ち方の例です。",
                    "AI 関数にファイルを渡すときは `TO_FILE('@tm_handson.shared.docs', relative_path)` でファイルを指定します。2-2b 以降の SQL で何度も出てきます。",
                ],
                "points": [
                    "結果は2行（CL-2605-0001 の海外旅行保険金請求書、CL-2611-0001 の事故写真）",
                    "`relative_path` の値が、ステージ上のファイル名になっている",
                ],
            },
            "2-2": {
                "heading": "2-2 請求書から項目を取り出す（AI_EXTRACT）",
                "fig": "p2-extract",
                "caption": "AI_EXTRACT の入力と結果。下段は 2-2a（元の PDF）と 2-2b（スキャン）の比較。スコアは検証時の値",
                "body": [
                    "AI_EXTRACT には、ファイルと「項目名：質問文」の組を渡します。"
                    "質問文に「月と日を MM-DD 形式で」のように形の指定を書くと、取り出した値の形がそろい、後の SQL で比べやすくなります"
                    "（請求書の記入例は年が「20XX」と伏せてあるため、月日だけを取り出します）。",
                    "`scores => TRUE` を付けると、項目ごとのスコア（0〜1）が `scoring` に入ります。"
                    "2-2a で元の PDF、2-2b で1面1ページのスキャンを読み、同じ項目のスコアがどう変わるかを比べます。",
                ],
                "points": [
                    "2-2a：事故日・保険期間・事故状況の値が記入例と違い、それらの score が低い",
                    "2-2b：12項目が記入例どおりになり、score が上がる。score の低い項目から人が確かめればよい",
                ],
            },
            "2-4": {
                "heading": "2-4 契約データと突き合わせる",
                "fig": "p2-check",
                "caption": "請求書の日付と契約の保険期間の比較。目盛りは等間隔ではない",
                "body": [
                    "請求書から取り出した月日は '05-03' のような文字列です。SQL で契約の始期の年を補って日付にし、`BETWEEN` で保険期間に入っているかを調べます。"
                    "日付にできなかった値も要確認（needs_review が TRUE）にします。",
                    "AI は書いてあるとおりに読み取っています。合わない箇所を見つけるのは、契約データとの決まった比較です。"
                    "**取り出すのは AI、比べるのは SQL、決めるのは人**という分担です。",
                ],
                "points": [
                    "`CORE.CLAIM_FORM_CHECKS` の4行のうち、手荷物遅延（10-10）と航空機遅延（03-10）の2行が needs_review TRUE",
                    "記入例は欄ごとに独立した例を書いているため、航空機関係の日付が保険期間と合わない",
                ],
            },
            "2-B": {
                "heading": "2-B 事故写真を確認する（2-5〜2-7）",
                "fig": "p2-photo",
                "caption": "写真から取り出す2種類の情報と、2-7 の3つの確認。値は検証時のもの",
                "body": [
                    "写真からは2種類の情報を取り出します。2-5 は AI_COMPLETE に画像を渡して、損傷の様子を文章にします。"
                    "2-6 は AI_EXTRACT で、写真に焼き込まれた日時の表示を取り出します。",
                    "2-7 では3つの確認をします。日時表示が事故日と同じ日かは、決まった比較なので SQL で調べます。"
                    "損傷が申告された事故状況と矛盾しないか、損害の確認に使える写真かは、申告の内容と 2-5 の文章を state にして Snowflake Decision で判定します。",
                    "1つでも要確認があれば人の確認に回ります。AI が「矛盾しない」と判定しても日時表示の不一致で止まるのは、AI の判定と決まったルールの両方で見ているからです。",
                ],
                "points": [
                    "2-6：日時表示が5件取れ、2026/11/03 の2件だけが `same_day` TRUE",
                    "2-6：`scores => TRUE` のスコアは、リストの要素ごとではなく、リスト全体に1つだけ返る",
                    "2-7：`CORE.CLAIM_PHOTO_CHECKS` の3行のうち、日時表示の行だけが needs_review TRUE",
                ],
            },
        },
        "closing": "Part 2 で作った `CORE.CLAIM_DOC_CHECKS` は、Part 5 の契約照会プロシージャ `get_policy_detail` が document_checks として返します。"
                   "代理店が「写真は届いていますか？不備はありますか？」と照会してきたとき、エージェントはこの表の結果をもとに答えます。",
    },
    3: {
        "notebook": "03_part3_yakkan.ipynb",
        "file": f"{GUIDE_DATE}-part3-yakkan-guide.html",
        "title": "Part 3 約款を引けるようにする",
        "lede": "約款4冊（1日自動車保険と海外旅行保険、それぞれ2版）を、商品と版ごとに検索できるようにします。"
                "本文は LAYOUT モード、図は AGENTIC モードで読み、図にしかない情報も検索できるようにします。"
                "あわせて版の間で何が変わったかを見つけ、人が確かめた改定だけをエージェントに渡します。",
        "summary": [
            "約款の全文は AI_PARSE_DOCUMENT（LAYOUT）で取り出し、ページごとの表 `KNOWLEDGE.YAKKAN_PAGES` にする",
            "LAYOUT では図は画像の参照しか残らない。図のあるページだけを AGENTIC で読み、種類（image_type）で分けて、中身のある図だけを検索に入れる",
            "AI で取り出したテキストどうしを比べると、読み取りのゆらぎも差分に出る。差分は候補として扱い、原本で確かめる",
            "検索の前に商品と版で絞らないと、契約に合わない版の条文が混ざる",
        ],
        "sections": {
            "overview": {
                "heading": "Part 3 の全体像",
                "fig": "p3-overview",
                "caption": "Part 3 で作る表と検索サービス。太枠は処理、二重線はテーブルとサービス",
                "body": [
                    "Part 3 の材料は、ステージ `SHARED.DOCS` にある約款 PDF 4冊です。まず AI_PARSE_DOCUMENT で1ページだけ取り出して結果の形を確かめ（3-1）、"
                    "次に4冊の全ページを取り出して、1ページ1行の表 `KNOWLEDGE.YAKKAN_PAGES`（本文は Markdown）を作ります（3-1b）。",
                    "図のあるページだけは AGENTIC モードで読み直し、図を種類で分けて、中身のある図を日本語の「図の説明」にします（3-1d・3-1e）。",
                    "この2つの表から、版の改定箇所の一覧（3-2）と、商品と版で絞れる検索サービス（3-3・3-4）を作ります。"
                    "用語の定義（3-5）だけは、表の形を保つため PDF から直接取り出します。",
                ],
                "points": [],
            },
            "3-1d": {
                "heading": "3-1d 図のあるページだけを AGENTIC モードで読む",
                "fig": "p3-figures",
                "caption": "同じページ（海外旅行保険 PDF p.27）を LAYOUT と AGENTIC で読んだ結果と、図の種類ごとの扱い。値は検証時のもの",
                "body": [
                    "LAYOUT モードでは、図は `![img-0.jpeg](img-0.jpeg)` という画像の参照として本文に残るだけです。"
                    "海外旅行保険の約款は、後遺障害等級表で「上肢の3大関節」という言葉を使いますが、どの関節が含まれるかは「注2 関節等の説明図」にしかありません。",
                    "AGENTIC モードは、本文は LAYOUT と同じ形で返し、画像ごとに種類（image_type）、要約（summary）、種類ごとの中身（details）を返します。"
                    "関節の図は diagram に分類され、部品のラベルに関節名が入ります。",
                    "分類を使って扱いを決めます。中身のある種類（diagram・chart・table・infographic）は日本語の「図の説明」にして検索に入れ、"
                    "二次元コードやロゴ（other）は入れません。AGENTIC は LAYOUT より1ページあたりの料金が高いので、図のあるページだけを読みます。",
                ],
                "points": [
                    "3-1d：7ページ、図13個。関節の図は diagram、p.164 の二次元コードは other",
                    "3-1d：summary は検証では英語で返った。部品のラベルは図の中の日本語のまま",
                    "3-1e：diagram の12個が、日本語の「図の説明」になる",
                ],
            },
            "3-2": {
                "heading": "3-2 改定箇所を見つける",
                "fig": "p3-diff",
                "caption": "差分の候補から、確定した改定に絞るまで。ページ数は検証時のもの",
                "body": [
                    "同じ商品の旧版と新版で、同じ位置のページどうしを比べます。比べる前に、版ごとに変わる文書番号や組版用の管理番号、空白を取り除きます。",
                    "それでも差分は多く出ます。AI が文字を読み取るときのゆらぎ（「ア」と「7」の取り違えなど）も差分になるためです。"
                    "1日自動車保険の本当の改定は、差分の出た20数ページのうち2ページだけでした。"
                    "差分は改定の候補として扱い、AI_COMPLETE で要約したうえで、**人が原本で確かめたページだけを確定（confirmed = TRUE）**にします。",
                ],
                "points": [
                    "3-2：1日自動車保険 25ページ前後、海外旅行保険 100ページ前後（ゆらぎは抽出のたびに変わるので、ページ数は人によって少し違う）",
                    "3-2b：p.61・p.70 は行政書士法の条番号の変更、p.47 は携行品の対象外の物の追加、p.73〜74 は航空機遅延の支払区分の変更と要約される。ゆらぎを改定と取り違えた要約も数ページ残る",
                    "3-2c：見本と同じ5行が confirmed TRUE になる",
                ],
            },
            "3-3": {
                "heading": "3-3 チャンク化して検索サービスを作る",
                "fig": "p3-chunk",
                "caption": "ページからチャンクを作り、Cortex Search サービスにするまで",
                "body": [
                    "検索は、ページより小さい単位（チャンク）で行います。SPLIT_TEXT_RECURSIVE_CHARACTER で本文を 1500 文字以内に分け、"
                    "隣のチャンクと 200 文字を重ねて、区切り目の文脈を残します。",
                    "各チャンクの先頭に約款名・表記ページ・PDF ページを書き込みます。検索結果のチャンクだけを見ても、どの版のどのページかが分かるようにするためです。"
                    "3-1e の図の説明は、図1つを1チャンク（chunk_type が figure）にして足します。",
                    "Cortex Search サービスは chunk 列を意味の近さで検索し、ATTRIBUTES に指定した version_id・product_code・chunk_type で、検索の前に絞り込めます。",
                ],
                "points": [
                    "3-3：本文のチャンク数が版ごとに 145 / 145 / 297 / 299 前後、図のチャンクが 2 / 2 / 4 / 4",
                    "3-3b：検証では作成に25秒ほどかかった",
                ],
            },
            "3-4": {
                "heading": "3-4 商品とバージョンで絞って検索する",
                "fig": "p3-search",
                "caption": "同じ質問を、絞り込みを変えて検索した結果。結果は検証時のもの",
                "body": [
                    "SEARCH_PREVIEW で検索サービスを呼び、filter で版を指定します。同じ質問でも、版を変えると引かれる条文の条番号が変わります。",
                    "絞り込みなしでは、商品も版も混ざった結果が返ります。契約に合う条文を引くには、検索の前に商品と版を決める必要があります。"
                    "Part 5 で、プロシージャが契約の商品と版を返すのはこのためです。",
                ],
                "points": [
                    "3-4：どちらの版も PDF p.61 が1位。2601版は「第1条の3第1項第4号」、2610版は「第1条の4第1項第4号」を含む",
                    "3-4b：2607版には「携帯電話、スマートフォン、ノート型パソコン」が対象外の物として載り、2404版には載っていない",
                    "3-4c：本文だけではどの関節が「上肢の3大関節」か分からない。図も含めると、関節の説明図のチャンクが上位に入る",
                ],
            },
        },
        "closing": "Part 3 で作った `KNOWLEDGE.YAKKAN_CHANGES`（確定した改定）と `KNOWLEDGE.YAKKAN_SEARCH`（本文と図の説明）は、Part 5 の get_yakkan_versions と yakkan_search になります。"
                   "3-5 で取り出した用語の定義（`KNOWLEDGE.GLOSSARY_CANDIDATES`）は、Part 4-3（参考）で中身を見ます。業務用語を Business Ontology に登録する流れは Part 8 で体験します。",
    },
    4: {
        "notebook": "04_part4_semantic.ipynb",
        "file": f"{GUIDE_DATE}-part4-semantic-guide.html",
        "title": "Part 4 データに意味を与える",
        "lede": "契約データの補償は AC04 のようなコードでしか入っていません。コードの意味、集計の作法、業務用語の定義を、それぞれ適切な場所に置きます。",
        "summary": [
            "意味の置き場所は4つ：列の COMMENT、コードマスタ、Semantic View、Business Ontology",
            "契約に適用される約款の版は、文書マスタの適用期間から SQL で決める（`CORE.POLICY_YAKKAN`）",
            "Semantic View は社内の分析用。代理店からの照会に答えるエージェントには直接つながない",
        ],
        "sections": {
            "overview": {
                "heading": "意味の置き場所",
                "fig": "p4-placement",
                "caption": "補償コード AC04 の意味を、役割ごとに4つの場所へ分けて置く",
                "body": [
                    "`CORE.POLICY_COVERAGES` の補償コードは、そのままでは代理店にもお客様にも伝わりません。意味を1か所に詰め込まず、役割ごとに置き場所を分けます。",
                    "列の COMMENT はデータを見る人とカタログ検索のための説明、コードマスタはコード値と名称の対応、"
                    "Semantic View は集計と結合の作法、Business Ontology は業務用語の正式な定義と同義語の置き場所です。",
                ],
                "points": [
                    "4-1：契約ごとの補償が AC01 などのコードで並んでいる",
                ],
            },
            "4-1b": {
                "heading": "4-1b 適用約款の対応表を作る",
                "fig": "p4-version",
                "caption": "契約の始期日と約款の版の適用期間",
                "body": [
                    "契約に適用される約款の版は、契約の商品と始期日で決まります。文書マスタ `SHARED.YAKKAN_DOCUMENTS` の適用期間"
                    "（effective_from 以上、effective_to 未満）に始期日が入る版を結合で選び、`CORE.POLICY_YAKKAN` に保存します。",
                    "版の選び方を SQL で決めておくと、エージェントが版を推測する必要がなくなります。Part 5 のプロシージャはこの表を読んで、契約の版を返します。",
                ],
                "points": [
                    "結果は4行。A1D-260814-0001 が ICHI_AUTO_2601、A1D-261103-0001 と A1D-261120-0001 が ICHI_AUTO_2610、9876543210 が OVERSEAS_2404",
                ],
            },
            "4-2": {
                "heading": "4-2 Semantic View を作る",
                "fig": "p4-sv",
                "caption": "POLICY_SERVICE_SV の表のつながりと、ディメンション・メトリクス・作法",
                "body": [
                    "Semantic View は、表のつながり（RELATIONSHIPS）、切り口（DIMENSIONS）、数える値（FACTS・METRICS）、日本語の同義語を1つのオブジェクトにまとめたものです。"
                    "Semantic View をツールに持つ Cortex Agent は、これを読んで日本語の質問から SQL を作ります（4-2c）。",
                    "`AI_SQL_GENERATION` には、SQL を作るときの作法（補償はコードではなく名称で表示する）を書きます。",
                ],
                "points": [
                    "4-2b：商品ごとの契約件数と事故件数が返る",
                    "4-2d：社内分析用のエージェントに「入金日時より前に発生した事故はある？」と聞くと、エージェントが作った SQL（system_execute_sql）と CL-2611-0002 が返る",
                ],
            },
        },
        "closing": "Part 4 で作った `CORE.POLICY_YAKKAN` は、Part 5 の get_policy_detail が契約の版を返すときに使います。"
                   "Semantic View は社内分析用のエージェント（4-2c）だけが使い、代理店からの照会に答えるエージェントにはつなぎません。自由に SQL を作るツールは、照会してきた代理店の担当外の契約にも届く経路になるためです。",
    },
    5: {
        "notebook": "05_part5_agent.ipynb",
        "file": f"{GUIDE_DATE}-part5-agent-guide.html",
        "title": "Part 5 代理店からの照会に答える",
        "lede": "これまでの Part で作った部品を Cortex Agent のツールとしてまとめ、代理店の担当者からの照会（お客様の安心さん・東京さんから受けた相談）に答えるエージェントを作ります。",
        "summary": [
            "ツールは4つ。振り分け・契約照会・版の照会はプロシージャ、約款の参照は Cortex Search",
            "照会できる範囲（ログインした代理店の担当契約だけ）は、エージェントへの指示ではなく、プロシージャと行アクセスポリシーで強制する",
            "版によって答えが変わる質問は、版を決めてから、その版で絞って検索する",
        ],
        "sections": {
            "overview": {
                "heading": "エージェントの部品",
                "fig": "p5-overview",
                "caption": "POLICY_INQUIRY_AGENT の4つのツールと、それぞれが読むデータ",
                "body": [
                    "エージェントは、instructions（振る舞いの指示）とスキル（業務の手順を書いた SKILL.md）を読み、質問に応じて4つのツールを呼びます。",
                    "3つのプロシージャは所有者の権限（EXECUTE AS OWNER）で動きます。エージェントを呼ぶロールにはプロシージャの USAGE だけを付ければよく、"
                    "契約の表そのものへの権限は要りません。照会できる範囲は、プロシージャの SQL と、契約の表の行アクセスポリシー（ログインユーザーの代理店の行だけを見せる）で決まります。",
                    "自由に SQL を作るツール（Part 4 の Semantic View）はつなぎません。照会してきた代理店の担当外の契約にも届く経路になるためです。",
                ],
                "points": [],
            },
            "5-3": {
                "heading": "5-3 担当契約の照会プロシージャ",
                "fig": "p5-verify",
                "caption": "get_policy_detail の担当代理店の確認と、返す照会結果",
                "body": [
                    "get_policy_detail は、証券番号の契約が、ログインした代理店の担当契約のときだけ、その契約の照会結果を返します。"
                    "代理店の確認は、チャットの文章ではなく、ログインユーザー（CURRENT_USER()）と契約の表の行アクセスポリシーで行います。"
                    "担当外の契約なら authorized：false と案内文だけを返し、契約があるかどうかも返しません。",
                    "引数はバインド変数で SQL に渡し、文字列に連結しません。WHERE 句で証券番号を固定しているので、ほかの契約の行は返りません。",
                ],
                "points": [
                    "5-3b：別の代理店（AG002）の契約なので `authorized` が false",
                    "5-3c：`policyholder` が安心 太郎、`yakkan_version_id` が ICHI_AUTO_2610、補償は名称、`document_checks` に写真の確認結果3件",
                ],
            },
            "5-3b": {
                "heading": "5-3b 約款の版の照会プロシージャ",
                "fig": "p5-versions",
                "caption": "get_yakkan_versions に渡す始期日と、返る版",
                "body": [
                    "契約がない質問（「来年の旅行なら？」）や、始期日が分からない一般照会でも、エージェントが版を決めてから検索できるようにします。"
                    "get_yakkan_versions は、商品と始期日から適用される版を返します。",
                    "始期日が空なら applicable_version_id は null ですが、キーは残します（OBJECT_CONSTRUCT_KEEP_NULL）。"
                    "版が決まらないことをエージェントに伝え、版ごとに答えさせるためです。改定箇所は Part 3 で確定したものだけを返します。",
                ],
                "points": [
                    "5-3e：2027-08-01 は OVERSEAS_2607、2026-05-01 は OVERSEAS_2404、空文字は null（キーは残る）",
                    "`changes` に p.47（携行品の対象外の物）と p.73〜74（航空機遅延）の要約が入る",
                ],
            },
            "5-6": {
                "heading": "5-6 会話テストで見るところ（T8 の例）",
                "fig": "p5-flow",
                "caption": "T8 の2問で、エージェントが呼ぶツールと版。検証で確認した振る舞い",
                "body": [
                    "T8 は、版によって答えが変わる質問です。1問目は契約（5月の旅行）があるので、get_policy_detail が返した版 OVERSEAS_2404 で検索します。"
                    "2問目は契約がない来年の旅行なので、get_yakkan_versions で版 OVERSEAS_2607 を決めてから検索します。",
                    "どちらも yakkan_search に VERSION_ID のフィルタが付いていることが大切です。フィルタがないと、2つの版の条文が混ざります。",
                ],
                "points": [
                    "エージェントの **プレビュー** タブで、各回答の **トレースを表示** を開き、T3 と T8 の yakkan_search に VERSION_ID のフィルタが付いていることを確かめる",
                    "T2 では、担当外の契約のあいだは契約の詳細が出ないことを確かめる",
                ],
            },
            "5-9": {
                "heading": "5-9〜5-12 評価で見つけて、直して、確かめる",
                "fig": "p5-eval",
                "caption": "評価データセットを2つの版で流し、質問ごとに比べる流れ。値は検証時のもの",
                "body": [
                    "評価データセットは、質問（`INPUT_QUERY`）と期待される振る舞い（`GROUND_TRUTH`）の2列の表から作ります。"
                    "評価を始めると、Snowflake が質問ごとにエージェントを動かし、指標ごとに点数と理由（explanation）を残します。answer_correctness と logical_consistency は LLM のジャッジが回答とトレースを読んで採点し、"
                    "tool_selection_accuracy は LLM を使わず、期待したツールの名前と回数で決まります。",
                    "この節では、**いまの版を評価 → 点の低い質問の理由を読む → 指示を1行直して版を作る → 同じデータセットで評価して比べる**、という流れを一度通します。"
                    "比べるときは、平均ではなく質問ごとに見ます。直した質問が上がっても、別の質問が実行ごとの揺れで下がることがあるためです。",
                ],
                "points": [
                    "5-10d：契約を照会しなくてよい質問で、証券番号を尋ねる（または触れる）ずれが見つかる。検証では T1・T7 が 0.67、T6 が 0.33",
                    "5-12d：v2_fixed で、T1・T7 が 1.0、T6 が 0.67 に上がった。T2 が 1.0 → 0.67 に下がる揺れもあった（ジャッジが期待値を厳しく読んだ）",
                    "tool_selection_accuracy は LLM を使わず、ツールの名前と回数で決まる。期待より多く呼ぶと下がる",
                ],
            },
        },
        "closing": "Part 5 のエージェントは、Snowflake CoWork（5-7）と SQL の DATA_AGENT_RUN からも同じように使えます。"
                   "評価（5-9〜5-12）で使った評価データセットは、設定を変えるたびに同じ物差しで確かめるために残しておきます。"
                   "次の Part 7 では、同じ部品を使って、社内の事故担当者向けのエージェントを作ります。Part 8 では、代理店の実績を集計するエージェントを3段階で育てます。"
                   "Part 6（オプション）では、Snowflake の外の AI アプリから MCP Server 経由でこのエージェントを呼びます。",
    },
    6: {
        "notebook": "06_option_gateway_mcp.ipynb",
        "file": f"{GUIDE_DATE}-part6-gateway-mcp-guide.html",
        "title": "Part 6（オプション）AI Gateway と MCP Server",
        "lede": "Part 5 のエージェントを、Snowflake の外にある AI アプリから使う形を試します。"
                "この Notebook の Python を外部の AI アプリに見立て、モデルの呼び出しを Cortex AI Gateway に、エージェントの呼び出しを MCP Server に通します。",
        "summary": [
            "外部アプリ（代理店システム）から見ると、Snowflake のエージェントは MCP のツール1つ。照会できる範囲や版の絞り込みは、これまでどおり Snowflake 側で守る",
            "外部アプリはサービスユーザーのキーペア JWT で認証し、最小権限のロールで呼ぶ",
            "AI Gateway の記録はモデルの呼び出しごと。エージェントの中の動きは、エージェント側の記録に残る",
        ],
        "sections": {
            "overview": {
                "heading": "外部 AI アプリの呼び出しの順番",
                "fig": "p6-overview",
                "caption": "外部 AI アプリ（この Notebook）が AI Gateway と MCP Server を呼ぶ順番",
                "body": [
                    "アプリは3つの段階で動きます。(1) 代理店の担当者の文章とツールの定義を AI Gateway 経由でモデルに送り、モデルがツールを選ぶ。"
                    "(2) アプリが MCP Server の tools/call でエージェントを呼ぶ。(3) エージェントの回答をモデルに返し、代理店への返答を作らせる。",
                    "どのツールをいつ使うかを決めるのは、外部アプリ側のモデルです。エージェントの中の振り分け・担当契約の照会・版の照会・検索は、Part 5 と同じように動きます。",
                ],
                "points": [],
            },
            "6-2": {
                "heading": "6-2 ロールとサービスユーザー（6-4 の認証を含む）",
                "fig": "p6-auth",
                "caption": "サービスユーザーの認証と、ロールに付与するもの・付与しないもの",
                "body": [
                    "外部アプリは、サービスユーザー TM_HANDSON_MCP_SVC として MCP Server と AI Gateway を呼びます。"
                    "サービスユーザーはパスワードを持たず、6-4 で登録する公開鍵と、Notebook のメモリにだけある秘密鍵で作った JWT で認証します。",
                    "ロール TM_HANDSON_MCP_CLIENT には、エージェントを呼ぶのに要るものだけを付けます。契約の表への SELECT は付けません。プロシージャが所有者の権限で読むためです。",
                ],
                "points": [
                    "6-2 の最後の SHOW GRANTS に、図の「付与するもの」が並んでいる",
                ],
            },
            "6-3": {
                "heading": "6-3 Notebook から自アカウントの REST API に出る",
                "fig": "p6-network",
                "caption": "Notebook のコンテナから自アカウントの REST API までの経路と、入口の確認",
                "body": [
                    "Notebook の Python はコンテナで動き、既定では外に通信できません。自アカウントのホストの 443 番だけを許可するネットワークルールと外部アクセス統合を作り、"
                    "6-3c で Notebook のサービスに付けます。",
                    "アカウントにネットワークポリシーがある場合は、入口で拒否されることがあります。Notebook からの要求は Snowflake の送信元 IP から届くためです。"
                    "6-3b は、サービスユーザーにだけその範囲を許可するポリシーを付けます。",
                ],
                "points": [
                    "6-3：`DESCRIBE NETWORK RULE` の value_list が `<組織名>-<アカウント名>.snowflakecomputing.com:443`（_ は -）",
                    "6-3b：アカウントにネットワークポリシーがなければ「何もしません」と返る",
                ],
            },
            "6-8": {
                "heading": "6-8 トレースを見る",
                "fig": "p6-trace",
                "caption": "1ターンの中の呼び出しと、それぞれの記録先",
                "body": [
                    "AI Gateway を通ったモデルの呼び出しは、1回が1行として `AGENT_TRACE_TABLE('SNOWFLAKE')` に記録されます。"
                    "アプリが付けたヘッダー（traceparent、会話 ID、baggage）が、trace_id などの項目として残ります。",
                    "MCP Server の tools/call は AI Gateway を通らないため、この表には出ません。エージェントの中で何が起きたかは、エージェント側の記録（GET_AI_OBSERVABILITY_EVENTS）で見ます。",
                ],
                "points": [
                    "6-8b：6-7b の2問はそれぞれ `model_calls` が 2、6-7c は 1",
                    "6-8c：`CORTEX_AGENT_REQUEST` と `ToolCall-…`、`CortexSearchService_…` が並ぶ",
                    "反映まで1分ほどかかる。結果が空なら、少し待って再実行する",
                ],
            },
        },
        "closing": "外部に公開したツールの結果（回答と、その中の契約情報）は、Snowflake の外のアプリとモデルに渡ります。"
                   "公開する前に、ツールが何を返すかを決めておきます。",
    },
    7: {
        "notebook": "07_part7_accident_report.ipynb",
        "file": f"{GUIDE_DATE}-part7-accident-report-guide.html",
        "title": "Part 7 事故報告書を作る",
        "lede": "11月3日の事故に届いた手書きの書類・メール・写真を AI で読み、突き合わせて要確認の点を見つけ、"
                "社内の承認・共有に使う事故報告書を1つにまとめます。最後に、社内向けのエージェントから CoWork で PowerPoint にします。",
        "summary": [
            "手書きのスキャン PDF（表・チェック欄を含む）も、メール（.eml）も、AI_EXTRACT にそのまま渡して項目を取り出す",
            "決まった比較は SQL、決まった比較にできない判断（修理項目と事故の整合）は Snowflake Decision。決めるのは人",
            "報告書は構造化出力で項目を決めて作る。Markdown・エージェントの回答・PowerPoint に同じ中身を使う",
        ],
        "sections": {
            "overview": {
                "heading": "Part 7 の全体像",
                "fig": "p7-overview",
                "caption": "届いた資料から事故報告書と共有用のファイルまでの流れ。太枠は AI 関数や SQL の処理、二重線はテーブル・ビュー",
                "body": [
                    "資料は5つあります。事故写真は Part 2 で読んだ結果（損傷の所見と日時表示の確認）を使い、残りの4つ（手書きの保険金請求書兼事故状況報告書、"
                    "手書きの修理見積書、お客様と修理工場のメール）を Part 7 で読みます。資料はすべてハンズオン用の架空のものです。",
                    "取り出した項目を契約データと突き合わせて確認結果にし、事故ごとに1つの JSON にまとめます（ビュー `ACCIDENT_DOSSIERS`）。"
                    "報告書も、社内向けのエージェントも、このまとめだけを読みます。",
                    "代理店向けの照会エージェント（Part 5）とは分けて、社内の事故担当者向けのエージェントを作ります。要確認の理由のような社内の情報を扱うためです。",
                ],
                "points": [],
            },
            "7-4": {
                "heading": "7-4 資料どうしと契約データを突き合わせる",
                "fig": "p7-checks",
                "caption": "決まった比較（SQL）と、修理項目ごとの判定（Snowflake Decision）。確率は検証4回の範囲",
                "body": [
                    "登録番号・事故の日時・入庫日・合計金額は、決まった比較なので SQL で調べます。明細を足して税を掛けた額が合計金額と一致するかの比較は、"
                    "AI が表の数字を読み違えていないかの確かめにもなります。",
                    "「この修理項目は今回の事故の損傷か」は決まった比較にできないので、申告された事故状況・写真の所見・修理工場のメールを state にして、"
                    "修理項目ごとに Snowflake Decision（noul）で確率を出します。前部の接触事故なので、リアバンパーの補修だけがはっきり低くなります。",
                    "前の工程の AI の読み違いは、後の判定にそのまま届きます。検証では、写真の所見が損傷の左右を取り違えていたとき、前部の修理項目まで確率が下がりました"
                    "（Part 2-5 の指示に「運転席から見た左右」を書いて直した）。",
                ],
                "points": [
                    "決まった比較の5行は needs_review FALSE（合計 398,000 円 × 1.1 = 437,800 円）",
                    "リアバンパー（すり傷）の補修は 0.25〜0.41 で needs_review TRUE。塗装は 0.62〜0.78 で、閾値 0.7 の前後で変わる",
                ],
            },
            "7-5": {
                "heading": "7-5・7-6 報告書と、社内向けのエージェント",
                "fig": "p7-report",
                "caption": "1つのまとめ（ACCIDENT_DOSSIERS）から、構造化出力の報告書と、エージェントの回答・PowerPoint を作る",
                "body": [
                    "AI_COMPLETE の `response_format` に JSON スキーマを渡すと、決まった項目（事故の内容、原因、損害、お問い合わせ、要確認の点、出典）を持つ JSON が返ります。"
                    "SQL で Markdown に組み立てて保存し、同じ JSON をエージェントのツール `get_accident_dossier` も返します。",
                    "指示には、「原因はお客様の申告によればで始める」「過失割合・支払の可否は書かない」「要確認は理由と出典を付ける」を書きます。"
                    "構造化出力が守るのは JSON の形で、中身が足りていることは守らないため、件数を SQL で確かめます。",
                    "CoWork の文書生成（PDF・Word・PowerPoint・HTML）には、エージェントにコード実行ツールが必要です（公式ドキュメント）。"
                    "コード実行の場所（サンドボックス）は表を直接読めないので、中身はツールが返した会話の内容から作られます。",
                ],
                "points": [
                    "7-5b：`repair_items` 5、`review_points` 4〜7、`inquiries` 4〜5。0 ならセルをもう一度実行する",
                    "7-5c：要確認の点にリアバンパーと写真の日時表示が出典付きで入る",
                    "7-6c：get_accident_dossier を呼び、下書きである旨を添えて答える",
                ],
            },
        },
        "closing": "Part 7 の報告書は下書きです。原因の判断や支払の可否は、担当者が原本を見て決めます。"
                   "同じ仕組みは、書類の種類と取り出す項目、突き合わせのルールを入れ替えれば、ほかの商品や業務にも使えます。",
    },
    8: {
        "notebook": "08_part8_context.ipynb",
        "file": f"{GUIDE_DATE}-part8-context-guide.html",
        "title": "Part 8 代理店の実績を集計するエージェントを育てる",
        "lede": "代理店の担当者が、自分の代理店の実績（契約件数・挙績・損害率）を聞いてきます。同じ質問を、Semantic View だけ、"
                "＋Business Ontology、＋Cortex Sense の3つの構成のエージェントに聞いて、正答がどう増えるかを比べます。",
        "summary": [
            "Semantic View は表のつながりと集計の仕方を知っているが、会社の言葉（挙績・ちょいのり保険）と現場の作法（テスト契約を除く）は知らない",
            "言葉の意味は Business Ontology に人が登録して承認する。現場の作法は Cortex Sense が文書とクエリ履歴から拾い、訂正で直す",
            "どの部品がどの種類のずれを直したかを、質問ごとに評価と SQL の突き合わせで確かめる（検証では 1/7 → 3/7 → 7/7）",
        ],
        "sections": {
            "overview": {
                "heading": "Part 8 の全体像",
                "fig": "p8-overview",
                "caption": "同じ7問を3つの構成のエージェントに聞いた結果。値は 2026-12-09 の検証（SQL の突き合わせ）",
                "body": [
                    "段階1は Semantic View `SALES.AGENCY_SALES_SV` だけを持つエージェントです。保険料の合計のような基本の集計は答えられますが、"
                    "「挙績」の定義を知らないため数え方を並べて決めず、「ちょいのり保険」が1日自動車保険の愛称であることも推測に頼ります。",
                    "段階2で Business Ontology の用語（ちょいのり保険・挙績・損害率）を引けるようにすると、言葉の意味の質問が直ります。"
                    "ただし、テスト契約（TST-）を除く、取下げの事故は数えない、という集計の作法は直りません。用語の意味ではないためです。",
                    "段階3で Cortex Sense のコンテキストを足すと、集計ルールの文書と先輩の集計 SQL から作った表の注意書きが届き、作法の質問も直ります。",
                ],
                "points": [],
            },
            "8-3": {
                "heading": "8-3・8-4 意味と作法の置き場所",
                "fig": "p8-roles",
                "caption": "Semantic View・Business Ontology・Cortex Sense が持つもの、作り方、効き始めるまでの時間",
                "body": [
                    "Business Ontology の用語は、下書き（Draft）を人が確かめて承認したものだけが使われます。承認してから検索に反映されるまで最大6時間かかります（公式ドキュメント）。",
                    "Cortex Sense は、取り込む範囲（scope.yaml）に書いた表・Semantic View・文書・クエリ履歴を読んでコンテキストを作ります。"
                    "Business Ontology のドメインに紐づけると、用語の定義も一緒に返します。ビルドには数時間かかることがあります（検証では約2分）。",
                    "反映とビルドに時間がかかるため、当日は参加者が作るところまで（8-1〜8-4）を行い、3つの比較は講師が前日までに準備したアカウントで見せます（8-5）。",
                ],
                "points": [
                    "8-3d：drafts に3つ（status：DRAFT）、approved が 3",
                    "8-4d：state が queued → building → finalizing → ready と進む",
                ],
            },
        },
        "closing": "1つの Semantic View だけで使う決まりなら、Semantic View の指示に書いても直せます。"
                   "会社で共有する意味は Business Ontology に、現場の作法と訂正は Cortex Sense に置くと、別の Semantic View やエージェントでも同じ答えになります。",
    },
}


def figure_numbers(part: int) -> dict[str, int]:
    """Part の中の図番号（sections の並び順で 1 から振る）"""
    return {key: i for i, key in enumerate(GUIDES[part]["sections"], start=1)}


def notebook_cell(part: int, key: str, first: bool) -> tuple[str, str]:
    """Notebook に差し込む図解セルの (title, Markdown)"""
    g = GUIDES[part]
    s = g["sections"][key]
    n = figure_numbers(part)[key]
    lines = [f"### 図解：{s['heading']}", "", f"![図{n} {s['caption']}](figures/{s['fig']}.png)", "",
             f"*図{n} {s['caption']}*", ""]
    for p in s["body"]:
        lines += [p, ""]
    if s["points"]:
        lines += ["**SQL を実行したら見るところ**", ""]
        lines += [f"- {p}" for p in s["points"]]
        lines.append("")
    if first:
        lines.append(f"> この Part の図解は、各節の SQL の前に入っています。まとめて読むときは `guide/{g['file']}` を"
                     "ダウンロードしてブラウザで開いてください。")
    return ("図解 全体像" if key == "overview" else f"図解 {key}"), "\n".join(lines).rstrip("\n")
