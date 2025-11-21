import strawberry
from typing import Optional, List
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from strawberry.fastapi import GraphQLRouter
# from db.database import Base, Session as SessionLocal, engine
from db.models import EmployeeModel
import redis

r = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)

EMPLOYEE_ID_COUNTER_KEY = "employee:id:counter"
EMPLOYEE_ALL_SET_KEY = "employee:all-set"

def employee_redis_key(emp_id: int) -> str:
    return f"employee:id:{emp_id}" # `(백틱)대신 f를 붙여서 파라미트를 넣는다.


@strawberry.type
class Employee:
    id: strawberry.ID
    name: str
    age: int
    job: str
    language:str
    pay: int

@strawberry.input
class EmployeeInput:
    name: str
    age: int
    job: str
    language: str
    pay: int

# ORM 객체 -> GraphQL 타입 변환 도우미
def redis_to_graphql(emp_id: int, emp: dict) -> Employee:
    return Employee(
        id = str(emp_id),
        name = emp.name,
        age= emp.age,
        job= emp.job,
        language = emp.language,
        pay = emp.pay
    )

@strawberry.type
class Query:
    @strawberry.field
    def employees(self) -> List[Employee]:
        ids = r.smembers(EMPLOYEE_ALL_SET_KEY)
        result: List[Employee] = []
        for id_str in ids:
            key = employee_redis_key(int(id_str))
            data = r.hgetall(key)
            if data:
                result.append(redis_to_graphql(int(id_str), data))
        result.sort(key=lambda emp: emp.pay)
        return result


@strawberry.type
class Mutation:
    @strawberry.mutation
    def createEmployee(self, input: EmployeeInput) -> Employee:
        # 등록 쿼리
        # 1) 새로운 직원 ID 생성
        new_id = r.incr("employees:id")

        # 2) Redis 해시 저장
        emp_key = employee_redis_key(new_id)
        r.hset(emp_key, mapping={
            "name": input.name,
            "age": input.age,
            "job": input.job,
            "language": input.language,
            "pay": input.pay,
        })

        # 3) 전체 직원 ID 목록 SET에 추가
        r.sadd(EMPLOYEE_ALL_SET_KEY, new_id) #몽고DB는 collection이라 읽는다.

        # 4) GraphQL Employee 반환
        return Employee(
            id=str(new_id),
            name=input.name,
            age=input.age,
            job=input.job,
            language=input.language,
            pay=input.pay
        )


    @strawberry.mutation
    def updateEmployee(self, id:strawberry.ID, input: EmployeeInput) -> Employee:
        # 수정 쿼리
        emp_id = int(id)

        # 직원 KEY
        emp_key = employee_redis_key(emp_id)

        # 1) 존재 여부 확인
        if not r.exists(emp_key):
            raise ValueError("Employee not found")

        # 2) 해시 업데이트
        r.hset(emp_key, mapping={
            "name": input.name,
            "age": input.age,
            "job": input.job,
            "language": input.language,
            "pay": input.pay,
        })

        # 3) 업데이트 후 값 다시 읽어서 반환
        updated = r.hgetall(emp_key)

        return Employee(
            id=str(emp_id),
            name=updated["name"],
            age=int(updated["age"]),
            job=updated["job"],
            language=updated["language"],
            pay=int(updated["pay"]),
        )

    @strawberry.mutation
    def deleteEmployee(self, id:strawberry.ID) -> strawberry.ID:
        print("id", id)
        emp_id = int(id)

        emp_key = employee_redis_key(emp_id)

        # 1) 존재 여부 확인
        if not r.exists(emp_key):
            raise ValueError("Employee not found")

        # 2) employee:{id} 데이터 삭제
        r.delete(emp_key)

        # 3) employees:all SET에서 제거
        r.srem(EMPLOYEE_ALL_SET_KEY, emp_id)

        # 4) 삭제된 ID 반환
        return id


schema = strawberry.Schema(query=Query, mutation=Mutation)
graphql_app = GraphQLRouter(schema)

def init_sample_data():
    """서버 최초 실행 시 Redis에 샘플 직원 데이터 넣기 (이미 있으면 스킵)"""

    # 이미 직원 데이터가 존재하면 스킵
    if r.scard(EMPLOYEE_ALL_SET_KEY) > 0:
        return

    samples = [
        {"name": "John",  "age": 35, "job": "frontend",  "language": "react",      "pay": 400},
        {"name": "Peter", "age": 28, "job": "backend",   "language": "java",       "pay": 300},
        {"name": "Sue",   "age": 38, "job": "publisher", "language": "javascript", "pay": 400},
        {"name": "Susan", "age": 45, "job": "pm",        "language": "python",     "pay": 500},
    ]

    for emp in samples:
        # 새로운 ID 증가
        new_id = r.incr(EMPLOYEE_ID_COUNTER_KEY)

        # 키 구성
        key = employee_redis_key(new_id)

        # Redis Hash 저장
        r.hset(key, mapping=emp)

        # 전체 직원 목록 set 추가 sadd는 중복제거
        r.sadd(EMPLOYEE_ALL_SET_KEY, new_id)



app = FastAPI()


@app.on_event("startup")
def startup_event():
    init_sample_data()


# CORS 설정
origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(graphql_app, prefix="/graphql")


@app.get("/")
async def root():
    return {"message": "FastAPI GraphQL Employee 서버 동작 중....."}






