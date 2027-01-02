DELETE_RESUME_SQL = '''
 update resume_reviews set is_deleted=true where id=:id
'''

INSERT_RESUME_SQL = '''
insert into resume_reviews (student_id, tenant_id, status, pdf_minio_path) values (
 :student_id,
 :tenant_id,
 'processing',
 ''
)
returning id
'''

SELECT_RESUME_LIST = '''
select id as review_id, status, created_at, weighted_score from resume_reviews where
is_deleted=false and tenant_id=:tenant_id and student_id=:student_id
'''

SELECT_RESUME_DETAIL = '''
select id as review_id, status, scores as dimension_scores, issues, summary, weighted_score, created_at
from resume_reviews where is_deleted=false and id=:id
'''

SUPPORT_EXT = ["pdf"]
MAX_FILE_SIZE = 10 * 1024 * 1024
