create table accounts (
    id integer primary key,
    owner text not null,
    balance numeric(12, 2) not null
);

insert into accounts (id, owner, balance) values
    (1, 'alice', 1000.00),
    (2, 'bob', 500.00),
    (3, 'carol', 250.00);
