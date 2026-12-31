"""
EmbeddingGemma 벡터 적재. 다시 실행해도 안전하다.

  uv run python tools/load_gemma_embeddings.py load --limit 20     # 20건만 적재하고 속도 확인
  uv run python tools/load_gemma_embeddings.py load                # TCA_DOC_SEM_CHUNK 전체
  uv run python tools/load_gemma_embeddings.py index               # Oracle 벡터 인덱스
  uv run python tools/load_gemma_embeddings.py neo4j               # TCA_CHUNK 에 복사하고 Neo4j 벡터 인덱스

입력은 DB 의 문서 제목과 CHUNK_BODY 로 만들고(trade/common/embedding.py), 그 입력의 해시가 같으면 건너뛴다.
기존 EMBEDDING 컬럼, embedding 속성, 기존 인덱스는 건드리지 않는다.
.env 의 ORACLE_USER 는 테이블을 고칠 수 있는 계정이어야 한다. 컬럼 DDL 은 database/oracle/ 에 있다.
"""

import argparse
import array
import hashlib
import os
import time

import oracledb
from dotenv import load_dotenv

from final_team2_fastapi.trade.common import embedding
from final_team2_fastapi.trade.common.neo4j_connection import create_neo4j_driver

SCHEMA = "TRADE_COMPLIANCE_ASSISTANT"
TABLE = f"{SCHEMA}.TCA_DOC_SEM_CHUNK"
INDEX = "IDX_TCA_DOC_SEM_CHUNK_EMBD_GEMMA"
BATCH = 32
GEMMA = embedding.SPECS["gemma"]


def connect():
    oracledb.defaults.fetch_lobs = False
    wallet = os.getenv("ORACLE_WALLET_LOCATION")
    return oracledb.connect(user=os.environ["ORACLE_USER"], password=os.environ["ORACLE_PASSWORD"], dsn=os.environ["ORACLE_DSN"],
                            config_dir=wallet, wallet_location=wallet, wallet_password=os.getenv("ORACLE_WALLET_PASSWORD"))


def load(connection, limit: int | None) -> None:
    cursor = connection.cursor()
    cursor.execute(f"""SELECT C.DOC_ID, C.SEM_CHUNK_NO, D.TITLE, C.CHUNK_BODY, C.EMBD_GEMMA_SRCH_TXT_HASH,
                              CASE WHEN C.EMBD_GEMMA IS NULL THEN 0 ELSE 1 END
                       FROM {TABLE} C JOIN {SCHEMA}.TCA_DOC D ON D.DOC_ID = C.DOC_ID ORDER BY C.DOC_ID, C.SEM_CHUNK_NO""")
    rows = cursor.fetchall()
    todo = []
    for doc_id, number, title, body, stored, has_vector in rows:
        text = embedding.document_input(title, body)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if not (has_vector and stored == digest):
            todo.append((doc_id, number, text, digest))
    print(f"전체 {len(rows)}건, 건너뜀 {len(rows) - len(todo)}건, 대상 {len(todo)}건")
    todo = todo[:limit] if limit else todo

    client = embedding.gemma_client().with_options(timeout=600.0)
    done, started = 0, time.perf_counter()
    for start in range(0, len(todo), BATCH):
        batch = todo[start:start + BATCH]
        response = client.embeddings.create(model=GEMMA.model, input=[row[2] for row in batch], encoding_format="float")
        vectors = [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
        if len(vectors) != len(batch) or any(len(vector) != GEMMA.dimension for vector in vectors):
            raise SystemExit("임베딩 개수나 차원이 맞지 않아 멈춥니다")
        cursor.executemany(f"""UPDATE {TABLE} SET EMBD_GEMMA = :1, EMBD_GEMMA_SRCH_TXT_HASH = :2,
                                   EMBD_GEMMA_CRT_DT = NVL(EMBD_GEMMA_CRT_DT, SYSTIMESTAMP), EMBD_GEMMA_UPD_DT = SYSTIMESTAMP
                               WHERE DOC_ID = :3 AND SEM_CHUNK_NO = :4""",
                           [(array.array("f", vector), digest, doc_id, number)
                            for vector, (doc_id, number, _, digest) in zip(vectors, batch)])
        connection.commit()
        done += len(batch)
        spent = time.perf_counter() - started
        print(f"{done}/{len(todo)}건 커밋, {spent:.1f}초, 건당 {spent / done:.2f}초", flush=True)


def create_index(connection) -> None:
    cursor = connection.cursor()
    cursor.execute(f"""CREATE VECTOR INDEX IF NOT EXISTS {SCHEMA}.{INDEX} ON {TABLE} (EMBD_GEMMA)
                       ORGANIZATION INMEMORY NEIGHBOR GRAPH DISTANCE COSINE WITH TARGET ACCURACY 95""")
    cursor.execute("SELECT index_name, index_type, status FROM all_indexes WHERE owner = :o AND index_name = :n", o=SCHEMA, n=INDEX)
    print("Oracle 인덱스", cursor.fetchone())


def copy_to_neo4j(connection) -> None:
    cursor = connection.cursor()
    cursor.execute(f"""SELECT DOC_ID, SEM_CHUNK_NO, EMBD_GEMMA, EMBD_GEMMA_SRCH_TXT_HASH,
                              EMBD_GEMMA_CRT_DT, EMBD_GEMMA_UPD_DT FROM {TABLE} WHERE EMBD_GEMMA IS NOT NULL""")
    rows = [{"doc_id": d, "no": int(n), "vector": list(v), "hash": h, "created": str(c), "updated": str(u)}
            for d, n, v, h, c, u in cursor.fetchall()]
    database = os.getenv("NEO4J_DATABASE") or None
    with create_neo4j_driver() as driver, driver.session(database=database) as session:
        matched = 0
        for start in range(0, len(rows), BATCH):
            matched += session.run("""
                UNWIND $rows AS row
                MATCH (n:TCA_CHUNK {doc_id: row.doc_id, sem_chunk_no: row.no})
                CALL db.create.setNodeVectorProperty(n, 'embd_gemma', row.vector)
                SET n.embd_gemma_search_text_hash = row.hash, n.embd_gemma_model = $model,
                    n.embd_gemma_created_at = row.created, n.embd_gemma_updated_at = row.updated
                RETURN count(n) AS c""", rows=rows[start:start + BATCH], model=GEMMA.model).single()["c"]
        print(f"Neo4j 복사: Oracle {len(rows)}건, 노드 {matched}개")
        session.run(f"""CREATE VECTOR INDEX {GEMMA.graph_index} IF NOT EXISTS FOR (n:TCA_CHUNK) ON n.embd_gemma
                        OPTIONS {{indexConfig: {{`vector.dimensions`: {GEMMA.dimension}, `vector.similarity_function`: 'cosine'}}}}""").consume()
        session.run("CALL db.awaitIndex($name, 600)", name=GEMMA.graph_index).consume()
        print("Neo4j 인덱스", session.run("SHOW VECTOR INDEXES YIELD name, state, populationPercent WHERE name = $name "
                                          "RETURN name, state, populationPercent", name=GEMMA.graph_index).data())


def main() -> None:
    parser = argparse.ArgumentParser(description="EmbeddingGemma 벡터 적재")
    parser.add_argument("step", choices=("load", "index", "neo4j"))
    parser.add_argument("--limit", type=int, help="load 에서 처음 N건만")
    args = parser.parse_args()
    load_dotenv()
    with connect() as connection:
        if args.step == "load":
            load(connection, args.limit)
        elif args.step == "index":
            create_index(connection)
        else:
            copy_to_neo4j(connection)


if __name__ == "__main__":
    main()
