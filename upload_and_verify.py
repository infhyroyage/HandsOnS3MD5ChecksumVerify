"""
S3 MD5チェックサム検証スクリプト

このスクリプトは、ローカルファイルをS3にアップロードし、
MD5チェックサムとETagを比較してデータ整合性を検証します。

使い方:
    python upload_and_verify.py <バケット名> <ファイルパス> [オブジェクトキー]

例:
    python upload_and_verify.py my-bucket sample.txt
    python upload_and_verify.py my-bucket sample.txt folder/sample.txt
"""

import hashlib
import os
import sys

import boto3
from botocore.exceptions import ClientError


def calculate_md5(file_path: str) -> str:
    """
    ファイルのMD5ハッシュを計算する

    Args:
        file_path: ファイルのパス

    Returns:
        MD5ハッシュ値(16進数文字列、小文字)
    """
    md5_hash = hashlib.md5()

    # ファイルを読み込んでMD5を計算
    # 大きなファイルでもメモリを節約するためにチャンク単位で読み込む
    with open(file_path, "rb") as f:
        # 8KBずつ読み込む
        for chunk in iter(lambda: f.read(8192), b""):
            md5_hash.update(chunk)

    return md5_hash.hexdigest()


def upload_file_to_s3(bucket_name: str, file_path: str, object_key: str) -> dict:
    """
    ファイルをS3にアップロードする

    Args:
        bucket_name: S3バケット名
        file_path: アップロードするファイルのパス
        object_key: S3上のオブジェクトキー

    Returns:
        アップロードレスポンス(ETagを含む)

    Raises:
        ClientError: S3操作でエラーが発生した場合
    """
    s3_client = boto3.client("s3")

    # ファイルをアップロード
    # put_objectを使用してレスポンスを取得
    with open(file_path, "rb") as f:
        response = s3_client.put_object(Bucket=bucket_name, Key=object_key, Body=f)

    return response


def get_etag_from_response(response: dict) -> str:
    """
    S3レスポンスからETagを取得する

    Args:
        response: S3のput_objectレスポンス

    Returns:
        ETag値(ダブルクォートを除去した16進数文字列)
    """
    etag = response.get("ETag", "")
    # ETagはダブルクォートで囲まれているので除去
    return etag.strip('"')


def verify_checksum(local_md5: str, etag: str) -> bool:
    """
    ローカルMD5とS3のETagを比較する

    Args:
        local_md5: ローカルファイルのMD5ハッシュ
        etag: S3から返されたETag

    Returns:
        一致した場合True、不一致の場合False
    """
    # 大文字小文字を無視して比較
    return local_md5.lower() == etag.lower()


def print_result(
    file_path: str,
    bucket_name: str,
    object_key: str,
    local_md5: str,
    etag: str,
    is_valid: bool,
) -> None:
    """
    検証結果を見やすく表示する
    """
    print("\n" + "=" * 60)
    print("S3 チェックサム検証結果")
    print("=" * 60)

    print("\n【ファイル情報】")
    print(f"  ローカルファイル : {file_path}")
    print(f"  ファイルサイズ   : {os.path.getsize(file_path):,} バイト")

    print("\n【S3情報】")
    print(f"  バケット名       : {bucket_name}")
    print(f"  オブジェクトキー : {object_key}")

    print("\n【チェックサム比較】")
    print(f"  ローカルMD5      : {local_md5}")
    print(f"  S3 ETag          : {etag}")

    print("\n【検証結果】")
    if is_valid:
        print("  ✅ 成功: MD5チェックサムが一致しました！")
        print("     データは正常にS3にアップロードされています。")
    else:
        print("  ❌ 失敗: MD5チェックサムが一致しません！")
        print("     データ転送中に破損した可能性があります。")
        print("     再アップロードを検討してください。")

        # マルチパートアップロードの可能性をチェック
        if "-" in etag:
            print("\n  ⚠️  注意: ETagに'-'が含まれています。")
            print("     これはマルチパートアップロードで転送された可能性を示します。")
            print("     マルチパートの場合、ETagはMD5とは異なる形式になります。")

    print("\n" + "=" * 60)


def main():
    """メイン関数"""
    # コマンドライン引数のチェック
    if len(sys.argv) < 3:
        print(
            "使い方: python upload_and_verify.py <バケット名> <ファイルパス> [オブジェクトキー]"
        )
        print("")
        print("引数:")
        print("  バケット名      : S3バケットの名前")
        print("  ファイルパス    : アップロードするローカルファイルのパス")
        print("  オブジェクトキー: (オプション) S3上のオブジェクトキー")
        print("                    省略した場合はファイル名が使用されます")
        print("")
        print("例:")
        print("  python upload_and_verify.py my-bucket sample.txt")
        print("  python upload_and_verify.py my-bucket sample.txt folder/sample.txt")
        sys.exit(1)

    bucket_name = sys.argv[1]
    file_path = sys.argv[2]

    # オブジェクトキーが指定されていない場合はファイル名を使用
    if len(sys.argv) >= 4:
        object_key = sys.argv[3]
    else:
        object_key = os.path.basename(file_path)

    # ファイルの存在確認
    if not os.path.exists(file_path):
        print(f"エラー: ファイルが見つかりません: {file_path}")
        sys.exit(1)

    # ファイルサイズの確認(5MB以上の場合は警告)
    file_size = os.path.getsize(file_path)
    if file_size >= 5 * 1024 * 1024:  # 5MB
        print("⚠️  警告: ファイルサイズが5MB以上です。")
        print(
            "   boto3のデフォルト設定ではマルチパートアップロードが使用される可能性があります。"
        )
        print("   その場合、ETagはMD5と一致しません。")
        print("")

    print(f"📁 ファイルを処理中: {file_path}")

    # Step 1: ローカルファイルのMD5を計算
    print("🔢 Step 1: ローカルファイルのMD5チェックサムを計算中...")
    local_md5 = calculate_md5(file_path)
    print(f"   計算完了: {local_md5}")

    # Step 2: S3にアップロード
    print("☁️  Step 2: S3にアップロード中...")
    print(f"   バケット: {bucket_name}")
    print(f"   キー: {object_key}")

    try:
        response = upload_file_to_s3(bucket_name, file_path, object_key)
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        error_message = e.response.get("Error", {}).get("Message", "Unknown error")
        print("\n❌ S3アップロードエラー:")
        print(f"   エラーコード: {error_code}")
        print(f"   メッセージ: {error_message}")

        if error_code == "NoSuchBucket":
            print(
                f"\n💡 ヒント: バケット '{bucket_name}' が存在するか確認してください。"
            )
        elif error_code == "AccessDenied":
            print(
                "\n💡 ヒント: AWS認証情報とバケットへのアクセス権限を確認してください。"
            )

        sys.exit(1)

    print("   アップロード完了!")

    # Step 3: ETagを取得
    print("🏷️  Step 3: S3からETagを取得中...")
    etag = get_etag_from_response(response)
    print(f"   取得完了: {etag}")

    # Step 4: チェックサムを検証
    print("🔍 Step 4: チェックサムを検証中...")
    is_valid = verify_checksum(local_md5, etag)

    # 結果を表示
    print_result(file_path, bucket_name, object_key, local_md5, etag, is_valid)

    # 終了コードを設定
    sys.exit(0 if is_valid else 1)


if __name__ == "__main__":
    main()
